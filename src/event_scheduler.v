// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module event_scheduler #(
    // 0: slot order; 1: compare deadlines at launch; 2: compare on submit;
    // 3: compare on submit, with shorter pulses first on equal deadlines.
    // 4: host specifies the insertion index among all unreleased records.
    // 5: reserve next tight position; 6: gate by configured pulse length;
    // 7: adapt that threshold to the previous encoder interval.
    // 8: allow a shorter job to pass one deadline on a large width difference.
    // 9: protect single-position jobs up to two positions ahead.
    parameter ARBITRATION = 0,
    parameter CHAINS = 0,
    parameter BATCH_DEPTH = 0
) (
    input  wire        clk, rst_n,
    input  wire [31:0] position,
    input  wire        submit, release_i,
    input  wire [1:0]  host_slot,
    input  wire [1:0]  insert_at,
    input  wire [15:0] task_id,
    input  wire        batch_arm, batch_clear,
    input  wire [7:0]  batch_address, batch_data,
    output wire        can_arm, batch_active, batch_locked, history_valid,
    output wire [31:0] history_position, batch_status,
    input  wire [15:0] step_budget,
    input  wire        linked, on_failure,
    input  wire [1:0]  parent,
    output wire        parent_present,
    output wire [11:0] states,
    input  wire [31:0] target, latest, width_cycles,
    input  wire        output_select, require_ready, action_ready,
    output wire [2:0]  host_state,
    output wire [15:0] host_id,
    output wire [31:0] host_start_position,
    output reg  [1:0]  pulses
);
    localparam [2:0] FREE=0, PENDING=1, RUNNING=2, COMPLETE=3,
                     EXPIRED=4, BLOCKED=5, CONFLICT=6, SKIPPED=7;

    reg [2:0] state [0:3];
    reg [15:0] ids [0:3];
    reg [31:0] targets [0:3], limits [0:3], widths [0:3], starts [0:3];
    reg [3:0] outputs, ready_required;
    reg [31:0] remaining [0:1];
    reg [1:0] owner [0:1];

    reg [3:0] dependent, failure_branch;
    reg [1:0] parents [0:3];
    assign parent_present = state[parent] != FREE;
    assign states = {state[3],state[2],state[1],state[0]};
    wire [3:0] waiting, enabled, skip, imminent, ended;
    wire [3:0] failed, two_away;
    // Prediction affects launch order only. Delay at most two configured
    // intervals on a stopped encoder. The first interval uses the host seed.
    reg [31:0] previous;
    reg [16:0] age;
    reg [15:0] measured;
    reg seen_edge;
    wire moved = position != previous;
    wire [15:0] threshold = ARBITRATION == 7 && measured != 0 ? measured : step_budget;
    wire may_hold = step_budget != 0 && (moved || age < {step_budget,1'b0});
    always @(posedge clk) begin
        if (!rst_n) begin
            previous <= position;
            age <= 0;
            measured <= 0;
            seen_edge <= 0;
        end else begin
            previous <= position;
            if (moved) begin
                if (seen_edge) measured <= age[16] ? 16'hffff : age[15:0];
                seen_edge <= 1;
                age <= 1;
            end else if (!(&age)) age <= age + 1'b1;
        end
    end

    // Each slot is checked in parallel. A losing eligible slot remains
    // BLOCKED and is reconsidered on later clocks until it expires.
    wire [31:0] target_distance [0:3];
    wire [31:0] limit_distance [0:3];
    reg [3:0] launch_mask, expire_mask, block_mask;
    reg [1:0] launch_lane;
    reg [1:0] launch_owner [0:1];
    reg lane_taken0, lane_taken1;
    wire [3:0] precedes [0:3];
    wire [31:0] incoming_minus_limit [0:3];
    wire [3:0] bypass [0:3];
    wire [1:0] priority_index [0:3];

    genvar g, a, b;
    generate
        for (g = 0; g < 4; g = g + 1) begin : distance_terms
            assign target_distance[g] = position - targets[g];
            assign limit_distance[g] = position - limits[g];
            if (ARBITRATION < 8) begin : no_bypass
                assign bypass[g] = 4'b0;
            end
            if (ARBITRATION == 0) begin : no_precedes
                assign precedes[g] = 4'b0;
            end
            assign waiting[g] = state[g] == PENDING || state[g] == BLOCKED;
            assign failed[g] = state[g] == EXPIRED || state[g] == CONFLICT;
            assign ended[g] = failed[g] || state[g] == COMPLETE || state[g] == SKIPPED;
            // The predecessor must exist at submit. Resolve its outcome before
            // a released slot can be reused. A skipped branch cannot trigger another.
            assign enabled[g] = !CHAINS || !dependent[g] ||
                (failure_branch[g] ? failed[parents[g]] : state[parents[g]] == COMPLETE);
            assign skip[g] = CHAINS && dependent[g] && ended[parents[g]] && !enabled[g];
            assign imminent[g] = waiting[g] && enabled[g] &&
                (!ready_required[g] || action_ready) &&
                target_distance[g] == 32'hffffffff && targets[g] == limits[g];
            assign two_away[g] = waiting[g] && enabled[g] &&
                (!ready_required[g] || action_ready) &&
                target_distance[g] == 32'hfffffffe && targets[g] == limits[g];
            if (ARBITRATION == 2 || ARBITRATION == 3 || ARBITRATION >= 5) begin : compare_incoming
                assign incoming_minus_limit[g] = latest - limits[g];
            end
        end
    endgenerate

    generate
        if (ARBITRATION == 4) begin : host_order
            // Slot contents never move. Keep rank until the result is released
            // so the host can calculate the next index without a status poll.
            reg [1:0] rank [0:3];
            reg [2:0] occupied;
            wire [1:0] index = {1'b0,insert_at} > occupied ? occupied[1:0] : insert_at;
            integer r;
            for (g=0; g<4; g=g+1) begin : rank_wires
                assign priority_index[g] = rank[g];
            end
            always @(posedge clk) begin
                if (!rst_n) begin
                    occupied <= 0;
                    for (r=0; r<4; r=r+1) rank[r] <= 0;
                end else if (submit) begin
                    occupied <= occupied + 1'b1;
                    for (r=0; r<4; r=r+1)
                        if (host_slot == r) rank[r] <= index;
                        else if (state[r] != FREE && rank[r] >= index)
                            rank[r] <= rank[r] + 1'b1;
                end else if (release_i) begin
                    occupied <= occupied - 1'b1;
                    for (r=0; r<4; r=r+1)
                        if (state[r] != FREE && rank[r] > rank[host_slot])
                            rank[r] <= rank[r] - 1'b1;
                end
            end
        end
        if (ARBITRATION != 0) begin : order_pair
            for (a=0; a<4; a=a+1) begin : left_slot
                if (ARBITRATION >= 8) begin : shorter_neighbor
                    for (b=0; b<4; b=b+1) begin : candidate
                        if (a == b) begin : self_candidate
                            assign bypass[a][b] = 0;
                        end
                        else begin : different
                            // Can b run ahead of a? Compute on submission while the
                            // configured interval is stable, outside the launch path.
                            reg can_pass;
                            always @(posedge clk) begin
                                if (!rst_n) can_pass <= 0;
                                else if (submit && host_slot == a)
                                    can_pass <= step_budget != 0 &&
                                        incoming_minus_limit[b] == 32'hffffffff &&
                                        {1'b0,widths[b]} + {17'b0,step_budget} <= {1'b0,width_cycles};
                                else if (submit && host_slot == b[1:0])
                                    can_pass <= step_budget != 0 &&
                                        incoming_minus_limit[a] == 1 &&
                                        {1'b0,width_cycles} + {17'b0,step_budget} <= {1'b0,widths[a]};
                            end
                            assign bypass[a][b] = can_pass;
                        end
                    end
                end
                assign precedes[a][a] = 1'b0;
                for (b=a+1; b<4; b=b+1) begin : right_slot
                    if (ARBITRATION == 1) begin : at_launch
                        assign precedes[a][b] = $signed(limit_distance[a]) >= $signed(limit_distance[b]);
                    end else if (ARBITRATION == 4) begin : by_rank
                        assign precedes[a][b] = priority_index[a] < priority_index[b];
                    end else begin : at_submit
                        wire old_tie = (ARBITRATION != 3 && ARBITRATION < 5) || width_cycles <= widths[b];
                        wire new_tie = (ARBITRATION != 3 && ARBITRATION < 5) || widths[a] <= width_cycles;
                        reg a_first;
                        always @(posedge clk) begin
                            if (!rst_n) a_first <= 1'b1;
                            else if (submit && host_slot == a)
                                a_first <= incoming_minus_limit[b][31] ||
                                           (incoming_minus_limit[b] == 0 && old_tie);
                            else if (submit && host_slot == b[1:0])
                                a_first <= !incoming_minus_limit[a][31] &&
                                           (incoming_minus_limit[a] != 0 || new_tie);
                        end
                        // When both tasks are eligible, both deadlines lie in
                        // the forward half-ring, so their signed difference
                        // preserves precedence across encoder wraparound.
                        assign precedes[a][b] = a_first;
                    end
                    assign precedes[b][a] = !precedes[a][b];
                end
            end
        end
    endgenerate

    integer c;
    integer other;
    reg [3:0] eligible, hold;
    wire [1:0] reserved = {|(imminent & outputs), |(imminent & ~outputs)};
    wire [1:0] upcoming = {|(two_away & outputs), |(two_away & ~outputs)};
    reg preferred;
    reg [1:0] winner;
    always @* begin
        launch_mask = 4'b0;
        expire_mask = 4'b0;
        block_mask = 4'b0;
        launch_lane = 2'b0;
        launch_owner[0] = 2'b0;
        launch_owner[1] = 2'b0;
        lane_taken0 = pulses[0];
        lane_taken1 = pulses[1];
        eligible = 4'b0;
        hold = 4'b0;
        preferred = 1'b0;
        winner = 0;
        other = 0; // Define the loop index even when no candidate is eligible.

        for (c = 0; c < 4; c = c + 1) begin
            if (waiting[c] &&
                !target_distance[c][31]) begin
                if (!limit_distance[c][31] && limit_distance[c] != 0) begin
                    expire_mask[c] = 1'b1;
                end else if (enabled[c] && (!ready_required[c] || action_ready)) begin
                    // Only defer flexible jobs. A short job can fill the gap.
                    hold[c] = ARBITRATION >= 5 && may_hold && reserved[outputs[c]] &&
                              limit_distance[c][31] && limit_distance[c] != 32'hffffffff &&
                              (ARBITRATION == 5 || widths[c] >= {16'b0,threshold});
                    if (ARBITRATION == 9)
                        hold[c] = may_hold && targets[c] != limits[c] &&
                            ((reserved[outputs[c]] && widths[c] >= {16'b0,step_budget}) ||
                             (upcoming[outputs[c]] && widths[c] >= {15'b0,step_budget,1'b0}));
                    eligible[c] = !hold[c];
                    block_mask[c] = hold[c];
                end
            end
        end

        for (c = 0; c < 4; c = c + 1) begin
            if (eligible[c]) begin
                preferred = 1'b1;
                if (ARBITRATION != 0)
                    for (other = 0; other < 4; other = other + 1)
                        if (eligible[other] && outputs[other] == outputs[c] && precedes[other][c])
                            preferred = 1'b0;

                winner = c[1:0];
                if (ARBITRATION >= 8 && preferred &&
                    (ARBITRATION != 9 || targets[c] != limits[c]))
                    for (other = 0; other < 4; other = other + 1)
                        if (eligible[other] && outputs[other] == outputs[c] &&
                            bypass[c][other] && (winner == c[1:0] || precedes[other][winner]))
                            winner = other[1:0];

                if (preferred && !outputs[c] && !lane_taken0) begin
                    launch_mask[winner] = 1'b1;
                    launch_lane[0] = 1'b1;
                    launch_owner[0] = winner;
                    lane_taken0 = 1'b1;
                end else if (preferred && outputs[c] && !lane_taken1) begin
                    launch_mask[winner] = 1'b1;
                    launch_lane[1] = 1'b1;
                    launch_owner[1] = winner;
                    lane_taken1 = 1'b1;
                end else begin
                    block_mask[c] = 1'b1;
                end
            end
        end
        if (ARBITRATION >= 8)
            block_mask = (block_mask | eligible) & ~launch_mask;
    end

    assign host_state = state[host_slot];
    assign host_id = state[host_slot] == FREE ? 16'b0 : ids[host_slot];
    assign host_start_position = starts[host_slot];

    // Optional finite replay. Snapshot four states and four launch positions
    // before re-arming. A common stride preserves all pairwise priorities.
    wire advance_batch;
    wire [7:0] stride;
    wire [3:0] original_links;
    generate
        if (BATCH_DEPTH > 0) begin : batches
            reg [3:0] count, requested, links;
            reg [7:0] pitch;
            reg [11:0] history [0:BATCH_DEPTH-1];
            reg [127:0] launches [0:BATCH_DEPTH-1];
            wire [3:0] future;
            for (g=0;g<4;g=g+1) begin : future_check
                assign future[g] = state[g] == PENDING && target_distance[g][31] &&
                                   limit_distance[g][31] && limit_distance[g] != 32'h80000000;
            end
            assign batch_active = count < requested;
            assign batch_locked = requested != 0;
            assign can_arm = !batch_locked && (&future) &&
                             batch_address >= 2 && batch_address <= BATCH_DEPTH && batch_data != 0;
            assign advance_batch = batch_active && (&ended) && count + 1'b1 < requested;
            assign stride = pitch;
            assign original_links = links;
            assign history_valid = batch_address < {4'b0, count};
            assign batch_status = {11'b0,batch_active,requested,count,
                                   history_valid ? history[batch_address[$clog2(BATCH_DEPTH)-1:0]] : 12'b0};
            wire [127:0] slice = launches[batch_address[$clog2(BATCH_DEPTH)-1:0]];
            assign history_position = slice[{batch_data[1:0],5'b0} +: 32];
            always @(posedge clk) begin
                if (!rst_n || batch_clear) begin
                    requested <= 0;
                    count <= 0;
                    links <= 0;
                    pitch <= 0;
                end else if (batch_arm) begin
                    requested <= batch_address[3:0];
                    count <= 0;
                    links <= dependent;
                    pitch <= batch_data;
                end else if (batch_active && (&ended)) begin
                    history[count[$clog2(BATCH_DEPTH)-1:0]] <= states;
                    launches[count[$clog2(BATCH_DEPTH)-1:0]] <= {starts[3],starts[2],starts[1],starts[0]};
                    count <= count + 1'b1;
                end
            end
        end else begin : no_batch
            assign {can_arm,batch_active,batch_locked,history_valid,advance_batch} = 5'b0;
            assign {stride,original_links} = 12'b0;
            assign {batch_status,history_position} = 64'b0;
        end
    endgenerate

    // The window feeds back through an adder on replay. A synchronous
    // clear folded into that logic can leave Q & ~Q reconvergence in the
    // mapped reset path. Use the flops' clear pins for these fields only.
    // The ASIC wrapper synchronizes reset release to clk.
    integer w;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (w=0; w<4; w=w+1) begin
                targets[w] <= 0;
                limits[w] <= 0;
            end
        end else if (advance_batch) begin
            for (w=0; w<4; w=w+1) begin
                targets[w] <= targets[w] + {24'b0,stride};
                limits[w] <= limits[w] + {24'b0,stride};
            end
        end else if (submit) begin
            targets[host_slot] <= target;
            limits[host_slot] <= latest;
        end
    end

    integer i;
    always @(posedge clk) begin
        if (!rst_n) begin
            pulses <= 0;
            dependent <= 0;
            outputs <= 0;
            ready_required <= 0;
            failure_branch <= 0;
            // Initialize output-lane feedback before the first pulse.
            // The mapped decrement/hold logic can otherwise propagate X.
            for (i=0; i<2; i=i+1) begin
                remaining[i] <= 0;
                owner[i] <= 0;
            end
            for (i=0; i<4; i=i+1) begin
                state[i] <= FREE;
                widths[i] <= 0;
                starts[i] <= 0;
                ids[i] <= 0;
                parents[i] <= 0;
            end
        end else begin
            for (i=0; i<4; i=i+1) begin
                if (CHAINS && dependent[i] && ended[parents[i]]) dependent[i] <= 0;
                if (waiting[i] && skip[i]) begin
                    state[i] <= SKIPPED;
                end else if (expire_mask[i]) begin
                    state[i] <= state[i] == BLOCKED ? CONFLICT : EXPIRED;
                end else if (launch_mask[i]) begin
                    state[i] <= RUNNING;
                    starts[i] <= position;
                end else if (block_mask[i]) begin
                    state[i] <= BLOCKED;
                end
            end

            for (i=0; i<2; i=i+1) begin
                if (launch_lane[i]) begin
                    pulses[i] <= 1;
                    remaining[i] <= widths[launch_owner[i]];
                    owner[i] <= launch_owner[i];
                end else if (pulses[i]) begin
                    if (remaining[i] == 1) begin
                        pulses[i] <= 0;
                        state[owner[i]] <= COMPLETE;
                    end else begin
                        remaining[i] <= remaining[i] - 1'b1;
                    end
                end
            end

            // Host commands take precedence over a scheduler update on the
            // same edge, preserving the existing submit/release interface.
            if (advance_batch) begin
                dependent <= original_links;
                for (i=0; i<4; i=i+1) begin
                    state[i] <= PENDING;
                    starts[i] <= 0;
                end
            end else if (submit) begin
                state[host_slot] <= PENDING;
                dependent[host_slot] <= CHAINS && linked;
                parents[host_slot] <= parent;
                failure_branch[host_slot] <= on_failure;
                ids[host_slot] <= task_id;
                widths[host_slot] <= width_cycles;
                outputs[host_slot] <= output_select;
                ready_required[host_slot] <= require_ready;
                starts[host_slot] <= 0;
            end else if (release_i) begin
                state[host_slot] <= FREE;
            end
        end
    end
endmodule

`default_nettype wire
