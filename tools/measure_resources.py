"""Optional local Windows measurement; outputs aggregate process metrics only."""
import argparse
import json
import statistics
import time
from pathlib import Path
import psutil


def main():
    parser=argparse.ArgumentParser(description='Measure GlasBar LU process resource usage')
    parser.add_argument('--seconds',type=int,default=30)
    parser.add_argument('--pid',type=int,action='append',help='Source-mode Python process ID; repeat if needed')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if not 2<=args.seconds<=600:parser.error('--seconds must be 2..600')
    if args.pid:processes=[psutil.Process(pid) for pid in dict.fromkeys(args.pid)]
    else:processes=[p for p in psutil.process_iter(['name']) if (p.info['name'] or '').casefold()=='glasbar_lu.exe']
    if not processes:parser.error('GlasBar_LU.exe not running; for source mode use --pid PROCESS_ID')
    for p in processes:p.cpu_percent()
    rss=[];cpu=[];private=[]
    cores=psutil.cpu_count() or 1
    try:
        for i in range(args.seconds):
            time.sleep(1)
            mem=[p.memory_info() for p in processes]
            rss.append(sum(m.rss for m in mem)/2**20)
            cpu.append(sum(p.cpu_percent() for p in processes)/cores)
            if all(hasattr(m,'private') for m in mem):private.append(sum(m.private for m in mem)/2**20)
    except (psutil.NoSuchProcess,psutil.AccessDenied):
        parser.error('A selected process exited or became inaccessible; repeat the measurement.')
    result={'seconds':args.seconds,'process_count':len(processes),'logical_cpus':cores,
            'working_set_sum_avg_mib':round(statistics.mean(rss),2),'working_set_sum_peak_mib':round(max(rss),2),
            'total_cpu_avg_pct':round(statistics.mean(cpu),2),'total_cpu_peak_pct':round(max(cpu),2)}
    if private:result['private_commit_sum_avg_mib']=round(statistics.mean(private),2)
    raw=json.dumps(result,indent=2);print(raw)
    if args.output:args.output.write_text(raw+'\n',encoding='utf-8')


if __name__=='__main__':main()
