"""Attach real simulator executables to a shared CPU budget before their first instruction."""
import atexit
import ctypes as ct
from ctypes import wintypes as wt
from collections import Counter
import os
from pathlib import Path
import subprocess
import threading
import psutil
from cpu_budget import assign, checked, close, configure_job, create, in_job, job_cpu_seconds, query_limits, query_rate, set_info


class NativeBudget:
    def __init__(self, config, allowed):
        self.cpus = config['logical_cpus']
        self.allowed = {Path(p).resolve() for p in allowed}
        self.job = checked(create(None, None))
        try:
            configure_job(self.job, config)
            rule = query_limits(self.job)
            rule.basic.flags |= 0x2000  # Terminate unfinished native simulations if the worker exits.
            checked(set_info(self.job, 9, ct.byref(rule), ct.sizeof(rule)))
        except BaseException:
            close(self.job)
            raise
        atexit.register(close, self.job)
        self.launched = Counter()
        self.lock = threading.Lock()
        self.rate = query_rate(self.job)
        self.mask = query_limits(self.job).basic.affinity

    def popen(self, args, **kwargs):
        path = Path(args[0]).resolve()
        if path not in self.allowed:
            raise ValueError(f'Unexpected research executable {path}')
        kwargs['creationflags'] = kwargs.get('creationflags', 0) | 0x4 | subprocess.CREATE_NO_WINDOW
        child = subprocess.Popen(args, **kwargs)
        try:
            handle = int(child._handle)
            checked(assign(self.job, handle))
            member = wt.BOOL()
            checked(in_job(handle, self.job, ct.byref(member)))
            assert member.value
            process = psutil.Process(child.pid)
            process.cpu_affinity(self.cpus)
            assert process.cpu_affinity() == self.cpus
            with self.lock:
                self.launched[path.name] += 1
            process.resume()
            return child
        except BaseException:
            child.kill()
            child.wait()
            raise

    def run(self, args, *, capture_output, timeout=None, check=False, input=None, **kwargs):
        if not capture_output:
            raise ValueError('Research runs require captured diagnostics')
        if input is not None:
            kwargs['stdin'] = subprocess.PIPE
        with self.popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs) as child:
            try:
                stdout, stderr = child.communicate(input, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                child.kill()
                exc.stdout, exc.stderr = child.communicate()
                raise
            except BaseException:
                child.kill()
                child.wait()
                raise
        result = subprocess.CompletedProcess(args, child.returncode, stdout, stderr)
        if check:
            result.check_returncode()
        return result

    def stats(self):
        with self.lock:
            return dict(worker=os.getpid(), cpu_seconds=job_cpu_seconds(self.job), rate=self.rate,
                affinity_mask=self.mask, cpu_ids=self.cpus, verified_before_resume=dict(self.launched))
