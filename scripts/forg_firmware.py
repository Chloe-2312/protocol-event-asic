#!/usr/bin/env python3
"""Small assembler for the retained FoRG-compatible protocol instruction set."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
PROGRAMS=('i2c_probe','event_wait_ready','event_uart_tx','event_spi_mode0')
OPCODES=dict(SET=0,WAIT=1,JMP=2,READ=3,MOVI=4,MOV=5,JNZ=6,SHR=7,SHL=8,OUT=9,DIR=10,ANDI=11,ADDI=12,HALT=13,FAULT=14,NOP=15)


def assemble(text, *, depth=32, pad=True):
    if not 1 <= depth <= 256:
        raise ValueError('instruction memory depth must be 1..256 words')
    labels={};rows=[]
    for line in text.splitlines():
        line=line.split(';')[0].strip()
        if not line:continue
        if line.endswith(':'):
            label=line[:-1].lower()
            if not re.fullmatch(r"[a-z_][a-z0-9_]*",label):raise ValueError("invalid label "+label)
            if label in labels:raise ValueError('duplicate label '+label)
            labels[label]=len(rows)
        else:rows.append(re.split(r'[\s,]+',line.upper()))
    if not 1<=len(rows)<=depth:raise ValueError(f'FoRG image requires 1..{depth} words')
    def reg(s):
        if not re.fullmatch('R[0-3]',s):raise ValueError('invalid register '+s)
        return int(s[1])
    def number(s,maximum=255):
        n=labels.get(s.lower()) if s.lower() in labels else int(s,0)
        if not 0<=n<=maximum:raise ValueError('operand out of range '+s)
        return n
    words=[]
    for row in rows:
        op,*a=row
        if op not in OPCODES:raise ValueError('unknown opcode '+op)
        code=OPCODES[op]<<12
        if op in ('HALT','FAULT','NOP'):
            if a:raise ValueError('unexpected operands')
        elif op in ('SET','WAIT','DIR','JMP'):
            if len(a)!=1:raise ValueError('expected one operand')
            code|=number(a[0],depth-1 if op=='JMP' else 255)
        elif op in ('READ','SHR','SHL','OUT'):
            if len(a)!=1:raise ValueError('expected one register')
            code|=reg(a[0])<<10
        elif op=='MOV':
            if len(a)!=2:raise ValueError('expected two registers')
            code|=(reg(a[0])<<10)|(reg(a[1])<<8)
        else:
            if len(a)!=2:raise ValueError('expected register and immediate')
            code|=(reg(a[0])<<10)|number(a[1],depth-1 if op=='JNZ' else 255)
        words.append(code)
    return words+[0xF000]*(depth-len(words)) if pad else words


def images():
    return {p:assemble((ROOT/'firmware'/f'{p}.asm').read_text()) for p in PROGRAMS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path, nargs="?", help="assembly file to assemble")
    parser.add_argument("--depth", type=int, default=256)
    args = parser.parse_args()
    if args.assembly:
        print(json.dumps(assemble(args.assembly.read_text(), depth=args.depth, pad=False)))
        return
    programs = images()
    print(json.dumps({name: hashlib.sha256(bytes(b for w in words for b in (w & 255, w >> 8))).hexdigest()
                      for name, words in programs.items()}, indent=2))


if __name__=='__main__':main()
