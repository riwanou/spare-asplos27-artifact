#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define NB_ROUNDS    50
#define REGION_SIZE  (128UL * 1024 * 1024)
#define PAGE_SIZE_   4096

static int first_cpu_of_node(int node)
{
    char path[128];
    int cpu = -1;
    snprintf(path, sizeof(path),
             "/sys/devices/system/node/node%d/cpulist", node);
    FILE *f = fopen(path, "r");
    if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(1); }
    fscanf(f, "%d", &cpu);
    fclose(f);
    return cpu;
}

static void pin_to_node(int node)
{
    int cpu = first_cpu_of_node(node);
    cpu_set_t s;
    CPU_ZERO(&s);
    CPU_SET(cpu, &s);
    sched_setaffinity(0, sizeof(s), &s);
}


static double elapsed_ms(struct timespec a, struct timespec b)
{
    return (b.tv_sec - a.tv_sec) * 1e3 + (b.tv_nsec - a.tv_nsec) * 1e-6;
}

static void          *g_array;
static pthread_barrier_t g_barrier;
static double         g_elapsed_ms;

static void *worker(void *arg)
{
    int id = *(int *)arg;
    pin_to_node(id);

    volatile char *p = g_array;
    size_t i;
    for (i = 0; i < REGION_SIZE; i += PAGE_SIZE_)
        p[i] = 1;

    pthread_barrier_wait(&g_barrier);

    if (id == 0) {
        struct timespec ts, te;
        clock_gettime(CLOCK_MONOTONIC, &ts);

        for (i = 0; i < REGION_SIZE; i += PAGE_SIZE_)
            munmap((char *)g_array + i, PAGE_SIZE_);

        clock_gettime(CLOCK_MONOTONIC, &te);
        g_elapsed_ms = elapsed_ms(ts, te);
    }

    pthread_barrier_wait(&g_barrier);
    return NULL;
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "Usage: %s <nthreads>\n", argv[0]);
        return 1;
    }

    int nthreads = atoi(argv[1]);
    if (nthreads < 1 || nthreads > 256) {
        fprintf(stderr, "nthreads must be 1..256\n");
        return 1;
    }

    double total_ms = 0;
    int    r, i;

    for (r = 0; r < NB_ROUNDS; r++) {
        g_array = mmap(NULL, REGION_SIZE, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (g_array == MAP_FAILED) { perror("mmap"); exit(1); }

        pthread_barrier_init(&g_barrier, NULL, nthreads);
        pthread_t tids[256];
        int ids[256];
        for (i = 0; i < nthreads; i++) {
            ids[i] = i;
            pthread_create(&tids[i], NULL, worker, &ids[i]);
        }
        for (i = 0; i < nthreads; i++)
            pthread_join(tids[i], NULL);
        pthread_barrier_destroy(&g_barrier);

        total_ms += g_elapsed_ms;
    }

    printf("  mean elapsed: %.3f ms\n", total_ms / NB_ROUNDS);
    return 0;
}
