"""Fail closed on post-route results, including electrical limits that can be warnings in LibreLane."""
import csv
from pathlib import Path
import sys
import math

def verify(run):
    with (run/'final/metrics.csv').open() as fp:
        data = dict(csv.reader(fp))
    zeros = ['route__drc_errors', 'design__lvs_error__count', 'antenna__violating__nets',
             'antenna__violating__pins', 'design__critical_disconnected_pin__count']
    for kind in ('cap', 'slew', 'fanout'):
        name = 'design__max_' + kind + '_violation__count'
        zeros.append(name)
        corners = [key for key in data if key.startswith(name + '__corner:')]
        if len(corners) < 3:
            raise SystemExit('Missing corner results for '+kind)
        zeros.extend(corners)
    failed = []
    for key in zeros + ['timing__setup__ws','timing__hold__ws']:
        value = float(data[key])
        print(key, value)
        if not math.isfinite(value) or (value != 0 if key in zeros else value < 0):
            failed.append(key)
    logs = list(run.glob('*-openroad-irdropreport/openroad-irdropreport.log'))
    if len(logs) != 1:
        raise SystemExit("Missing final power grid report")
    log = logs[0].read_text()
    for rail in ('VPWR', 'VGND'):
        if f'All shapes on net {rail} are connected.' not in log:
            failed.append(rail)
    if failed:
        raise SystemExit('Physical checks failed for ' + ', '.join(failed))

if __name__ == '__main__':
    verify(Path(sys.argv[1]))
