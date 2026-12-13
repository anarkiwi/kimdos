; KIMDOS remote mode: requests from a host over fastlink, answered one at a
; time.  docs/remote.md describes the protocol.
;
; Every frame is a length n, then n bytes: type, sequence number, payload,
; and the CRC-16/XMODEM of everything before it, high byte first.  A request
; is received whole into fl_buf before the bus is touched; the reply is built
; in rm_tx and kept, so a request repeated with the same sequence number gets
; the same reply without being done twice.

        .setcpu "6502"
        .include "kimdos.inc"
        .include "fastlink.inc"

VERSION = 1
MAXDATA = 248                   ; data bytes a read or write frame carries
HEAD    = 3                     ; length, type, sequence

        .export remote

        .segment "CODE"

; Serve requests at the link's rate, 38400 baud if the monitor has the line,
; until a Q request.
remote: cld
        lda fl_rate
        bne :+
        lda #FL_38400
        jsr fl_select
:       lda #0
        sta cached
rloop:  lda #0
        jsr fl_recv
        lda fl_buf
        cmp #HEAD + 1
        bcc bad
        jsr rxcrc
        bne bad
        lda cached
        beq fresh
        lda fl_buf+2
        cmp rm_tx+2
        bne fresh
        jsr txsend              ; the reply to this went astray: again
        jmp rloop

bad:    jsr fl_purge
        ldx #<nak
        ldy #>nak
        lda #NAKLEN
        jsr fl_send
        jmp rloop

fresh:  lda #0
        sta cached
        sta txn
        lda fl_buf+2
        sta rm_tx+2
        ldy #NTYPES - 1
find:   lda fl_buf+1
        cmp types,y
        beq found
        dey
        bpl find
unknown:
        lda #'?'
        bne reply
found:  lda fl_buf
        cmp minlen,y
        bcc unknown
        lda types,y
        sta rm_tx+1
        jsr dispatch
        lda rm_tx+1
reply:  sta rm_tx+1
        jsr txdone
        jsr txsend
        inc cached
        lda rm_tx+1
        cmp #'Q'
        bne rloop
        rts

dispatch:
        lda hdlhi,y
        pha
        lda hdllo,y
        pha
        rts

; CRC of fl_buf[0..n]: zero, Z = 1, if the frame is whole.
rxcrc:  lda #0
        sta fl_crcv
        sta fl_crcv+1
        tax
:       lda fl_buf,x
        jsr fl_crc
        cpx fl_buf
        beq :+
        inx
        bne :-
:       lda fl_crcv
        ora fl_crcv+1
        rts

; Length and CRC onto the reply in rm_tx.
txdone: lda txn
        clc
        adc #HEAD
        sta count               ; bytes before the CRC
        adc #1
        sta rm_tx
        lda #0
        sta fl_crcv
        sta fl_crcv+1
        tax
:       lda rm_tx,x
        jsr fl_crc
        inx
        cpx count
        bne :-
        lda fl_crcv+1
        sta rm_tx,x
        lda fl_crcv
        sta rm_tx+1,x
        rts

txsend: ldx rm_tx
        inx
        txa
        ldx #<rm_tx
        ldy #>rm_tx
        jmp fl_send

; A onto the reply's payload; X is lost.
put:    ldx txn
        sta rm_tx+HEAD,x
        inc txn
        rts

putst:  lda iec_st
        jmp put

; I [device, jiffy]: set those if given, then report.
h_info: lda fl_buf
        cmp #HEAD + 3
        bne :+
        lda fl_buf+3
        sta dos_dev
        lda fl_buf+4
        sta iec_jiffy
:       lda #VERSION
        jsr put
        lda #MAXDATA
        jsr put
        lda fl_rate
        jsr put
        lda dos_dev
        jsr put
        lda iec_jiffy
        and #1
        jmp put

; O sa name: open a channel.
h_open: lda fl_buf
        sec
        sbc #HEAD + 2
        ldx #<(fl_buf + 4)
        ldy #>(fl_buf + 4)
        jsr dos_setnam
        lda fl_buf+3
        jsr dos_open
        jmp putst

; R sa max: status, then up to max bytes from a channel.
h_read: lda fl_buf+4
        cmp #MAXDATA + 1
        bcc :+
        lda #MAXDATA
:       clc
        adc #1                  ; and the status byte
        sta count
        jsr put
        lda fl_buf+3
        jsr dos_chkin
        bcs rdend
:       lda txn
        cmp count
        bcs rdbus
        jsr dos_getb
        bcs rdbus
        tax
        lda iec_st
        and #ST_RTO
        bne rdbus               ; nothing came: no byte to pass on
        txa
        jsr put
        jmp :-
rdbus:  jsr iec_untlk
rdend:  lda iec_st
        sta rm_tx+HEAD
        rts

; W sa data: write to a channel.
h_write:
        lda fl_buf+3
        jsr dos_chkout
        bcs wrst
        ldx fl_buf
        dex
        stx count               ; the CRC's first byte, one past the data
        ldx #4
:       cpx count
        beq :+
        lda fl_buf,x
        stx idx
        jsr iec_ciout
        ldx idx
        inx
        bne :-
:       jsr iec_unlsn
wrst:   jmp putst

; C sa: close a channel.
h_close:
        lda fl_buf+3
        jsr dos_close
        jmp putst

; D [command]: send a DOS command if given, then the drive's status, its
; number first ($FF if no device answered).
h_dos:  lda fl_buf
        sec
        sbc #HEAD + 1
        beq :+
        ldx #<(fl_buf + 3)
        ldy #>(fl_buf + 3)
        jsr dos_setnam
        jsr dos_cmd
:       jsr dos_status
        jsr put
        ldy #0
:       lda dos_errbuf,y
        beq :+
        jsr put
        iny
        bne :-
:       rts

; Q: back to the shell, once the reply is out.
h_quit: rts

types:  .byte "IORWCDQ"
NTYPES = * - types
minlen: .byte HEAD + 1, HEAD + 2, HEAD + 3, HEAD + 2, HEAD + 2, HEAD + 1, HEAD + 1
.define HANDLERS h_info-1, h_open-1, h_read-1, h_write-1, h_close-1, h_dos-1, h_quit-1
hdllo:  .lobytes HANDLERS
hdlhi:  .hibytes HANDLERS
nak:    .byte HEAD + 1, 'N', 0, $F2, $03
NAKLEN = * - nak

        .segment "BSS"
cached: .res 1
txn:    .res 1
count:  .res 1
idx:    .res 1
rm_tx:  .res 256
