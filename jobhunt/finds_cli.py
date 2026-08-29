"""Command line executable for RHOBEAR Finds."""
from __future__ import annotations
import argparse, json
from . import career

def main(argv=None):
 p=argparse.ArgumentParser(prog='finds',description='RHOBEAR Finds career operating system')
 sub=p.add_subparsers(dest='cmd',required=True)
 sub.add_parser('status'); top=sub.add_parser('top'); top.add_argument('--queue',choices=['primary','bridge','all'],default='all'); top.add_argument('--limit',type=int,default=10)
 for name in ('refresh','resume','pause','hired'): sub.add_parser(name)
 for name in ('approve','reject','application','start-application'):
  x=sub.add_parser(name); x.add_argument('job_id')
 args=p.parse_args(argv)
 if args.cmd=='status': out=career.status()
 elif args.cmd=='top': out=career.top_jobs(args.limit,args.queue)
 elif args.cmd=='refresh': out=career.refresh_now()
 elif args.cmd=='resume': out=career.resume_agent()
 elif args.cmd=='pause': out=career.pause()
 elif args.cmd=='hired': out=career.mark_hired()
 elif args.cmd=='approve': out=career.approve_job(args.job_id)
 elif args.cmd=='reject': out=career.reject_job(args.job_id)
 elif args.cmd=='application': out=career.application_status(args.job_id)
 elif args.cmd=='start-application': out=career.start_application(args.job_id)
 print(json.dumps(out,indent=2,ensure_ascii=False,default=str))
 return 0
if __name__=='__main__': raise SystemExit(main())
