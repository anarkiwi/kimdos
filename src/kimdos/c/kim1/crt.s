; KIM-1 llvm-mos start-up and exit: decimal mode off, exit to the monitor.

        .include "kim1.inc"

        .section .init.050,"ax",@progbits
        cld

        .section .text._Exit,"ax",@progbits
        .globl _Exit
_Exit:  jmp KIM_START
