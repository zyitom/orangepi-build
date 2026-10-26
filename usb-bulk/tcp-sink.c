/*
 * tcp-sink.c -- ON THE BOARD. Raw TCP throughput endpoint for the USB network
 * gadgets (ncm-gadget.sh). No iperf3/nc on the Tina image, but gcc is:
 *
 *   gcc -O2 -o /tmp/tcp-sink tcp-sink.c
 *   /tmp/tcp-sink [port]        # default 5201, IPv6 any (link-local works)
 *
 * Per connection, the first byte from the client picks the direction:
 *   'R'  client sends, board reads and discards  (PC -> board)
 *   'W'  board writes zeros until the client closes (board -> PC)
 * The board prints bytes and MB/s for each connection.
 */
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

static double now(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
	static char buf[1 << 20];
	int port = argc > 1 ? atoi(argv[1]) : 5201;
	struct sockaddr_in6 a = { .sin6_family = AF_INET6, .sin6_port = htons(port) };
	int one = 1, s = socket(AF_INET6, SOCK_STREAM, 0);

	setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
	if (bind(s, (struct sockaddr *)&a, sizeof(a)) || listen(s, 1)) {
		perror("bind/listen");
		return 1;
	}
	printf("listening on [::]:%d\n", port);
	fflush(stdout);
	for (;;) {
		int c = accept(s, NULL, NULL);
		char mode = 0;
		long long n = 0;
		ssize_t r;
		double t0;

		if (c < 0)
			continue;
		if (read(c, &mode, 1) != 1) {
			close(c);
			continue;
		}
		t0 = now();
		if (mode == 'W') {
			while ((r = write(c, buf, sizeof(buf))) > 0)
				n += r;
		} else {
			while ((r = read(c, buf, sizeof(buf))) > 0)
				n += r;
		}
		t0 = now() - t0;
		printf("%s %lld bytes in %.2f s = %.1f MB/s\n",
		       mode == 'W' ? "board->pc" : "pc->board", n, t0, n / t0 / 1e6);
		fflush(stdout);
		close(c);
	}
}
