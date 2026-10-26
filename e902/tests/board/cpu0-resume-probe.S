/* CPU0 resume probe: runs from SRAM A2 (ARM 0x0006F800) with the MMU off,
 * prints what DRAM looks like from the A55 side, then enters BL31's warm
 * boot entry. No stack: helpers return through x29/x28. */
	.text
	.global _start
_start:
	movz	x20, #0x0000
	movk	x20, #0x0250, lsl #16		/* UART0 */
	adr	x22, banner
	bl	puts
	adr	x23, addrs
1:	ldr	x24, [x23], #8
	cbz	x24, 2f
	mov	x0, x24
	bl	puthex
	mov	w0, #'='
	bl	putc
	ldr	w0, [x24]
	bl	puthex
	mov	w0, #' '
	bl	putc
	b	1b
2:	mov	w0, #'\r'
	bl	putc
	mov	w0, #'\n'
	bl	putc
	movz	x0, #0x0228
	movk	x0, #0x4800, lsl #16
	br	x0

/* putc(w0): wait for THRE, write THR; clobbers w1; returns via x30 */
putc:
3:	ldr	w1, [x20, #0x14]
	tbz	w1, #5, 3b
	strb	w0, [x20]
	ret

/* puts(x22): returns via x29 */
puts:
	mov	x29, x30
4:	ldrb	w0, [x22], #1
	cbz	w0, 5f
	bl	putc
	b	4b
5:	ret	x29

/* puthex(w0): 8 hex digits; clobbers x2..x4; returns via x28 */
puthex:
	mov	x28, x30
	mov	w2, w0
	mov	w3, #28
6:	lsr	w4, w2, w3
	and	w4, w4, #0xf
	cmp	w4, #10
	add	w0, w4, #'0'
	add	w5, w4, #('a' - 10)
	csel	w0, w5, w0, ge
	bl	putc
	subs	w3, w3, #4
	b.ge	6b
	ret	x28

	.align 3
addrs:
	.quad	0x48000228, 0x48000100, 0x48000140, 0x48000180, 0x48008040, 0x41000000, 0
banner:
	.asciz	"\r\n[cpu0 probe] "
