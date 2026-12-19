#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#define main original_stream_main
#include "../stream.cpp"
#undef main

#include <cerrno>
#include <sys/syscall.h>
#include <unistd.h>

const int PROBE_ALIGNMENT = 128;
const int PROBE_BLOCK = PROBE_ALIGNMENT / sizeof(double);

struct Snapshot {
    long tid;
    int cpu;
    int get_rc;
    cpu_set_t allowed;
};

Snapshot snapshot() {
    Snapshot value;
    value.tid = syscall(SYS_gettid);
    CPU_ZERO(&value.allowed);
    value.get_rc = sched_getaffinity(0, sizeof(value.allowed), &value.allowed);
    value.cpu = sched_getcpu();
    return value;
}

std::string cpu_list(const cpu_set_t& mask) {
    std::ostringstream out;
    bool first = true;
    for (int cpu = 0; cpu < CPU_SETSIZE; cpu++) {
        if (CPU_ISSET(cpu, &mask)) {
            if (!first) out << ';';
            out << cpu;
            first = false;
        }
    }
    return out.str();
}

int main(int argc, char* argv[]) {
    long long n = std::atoll(argv[1]);
    read_cpus(argv[2]);
    int threads = thread_cpus.size();
    omp_set_dynamic(0);
    omp_set_num_threads(threads);
    double *a, *b, *c;
    posix_memalign((void**)&a, PROBE_ALIGNMENT, n * sizeof(double));
    posix_memalign((void**)&b, PROBE_ALIGNMENT, n * sizeof(double));
    posix_memalign((void**)&c, PROBE_ALIGNMENT, n * sizeof(double));

    std::vector<Snapshot> before(threads), bound(threads), after(threads);
    std::vector<int> bind_rc(threads), bind_errno(threads);
    std::cout << "region,kernel,thread,tid,phase,expected_cpu,actual_cpu,"
                 "allowed_count,allowed_cpus,bind_rc,bind_errno,get_rc\n";

    // Сначала первое заполнение, затем три прохода по четырём операциям.
    for (int region = 0; region < 13; region++) {
        int kernel = region == 0 ? -1 : (region - 1) % 4;
#pragma omp parallel
        {
            int thread = omp_get_thread_num();
            before[thread] = snapshot();
            cpu_set_t set;
            CPU_ZERO(&set);
            CPU_SET(thread_cpus[thread], &set);
            errno = 0;
            bind_rc[thread] = sched_setaffinity(0, sizeof(set), &set);
            bind_errno[thread] = errno;
            bound[thread] = snapshot();

            int team = omp_get_num_threads();
            long long blocks = (n + PROBE_BLOCK - 1) / PROBE_BLOCK;
            long long begin = std::min(n, blocks * thread / team * PROBE_BLOCK);
            long long end = std::min(n, blocks * (thread + 1) / team * PROBE_BLOCK);
            long long count = end - begin;
            if (kernel == -1) {
                for (long long i = begin; i < end; i++) {
                    a[i] = 1.0; b[i] = 2.0; c[i] = 0.0;
                }
            }
            if (kernel == 0) copy_kernel(a + begin, c + begin, count, 8);
            if (kernel == 1) scale_kernel(c + begin, b + begin, count, 8);
            if (kernel == 2) add_kernel(a + begin, b + begin, c + begin, count, 8);
            if (kernel == 3) triad_kernel(b + begin, c + begin, a + begin, count, 8);
            after[thread] = snapshot();
        }
        for (int thread = 0; thread < threads; thread++) {
            Snapshot values[3] = {before[thread], bound[thread], after[thread]};
            const char* phases[3] = {"before_bind", "after_bind", "after_work"};
            for (int phase = 0; phase < 3; phase++) {
                Snapshot& value = values[phase];
                std::cout << region << ',' << kernel << ',' << thread << ','
                          << value.tid << ',' << phases[phase] << ','
                          << thread_cpus[thread] << ',' << value.cpu << ','
                          << CPU_COUNT(&value.allowed) << ',' << cpu_list(value.allowed)
                          << ',' << bind_rc[thread] << ',' << bind_errno[thread]
                          << ',' << value.get_rc << '\n';
            }
        }
    }
    volatile double result = a[n / 2] + b[n / 2] + c[n / 2];
    (void)result;
    free(a); free(b); free(c);
}
