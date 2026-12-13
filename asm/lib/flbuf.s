; fastlink's 256 byte frame buffer, for programs that do not provide one.

        .include "fastlink.inc"

        .segment "BSS"
fl_buf: .res 256
