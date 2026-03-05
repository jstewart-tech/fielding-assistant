import logging
from datetime import datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()

# Business hours: 8 AM - 8 PM local time
BUSINESS_HOUR_START = 8
BUSINESS_HOUR_END = 20

def start_scheduler():
    logger.info("Starting background scheduler...")
    scheduler.start()

def stop_scheduler():
    logger.info("Stopping background scheduler...")
    scheduler.shutdown()

def schedule_smart_job(job_func, **kwargs):
    """
    Schedules a job with adaptive polling:
    - Every 30 minutes during business hours (8 AM - 8 PM)
    - Every 2 hours during off-hours (8 PM - 8 AM)
    
    Uses a 30-minute base interval and skips off-hours runs
    unless 2 hours have passed since the last execution.
    """
    last_run = {'time': None}
    
    def smart_wrapper():
        now = datetime.now()
        hour = now.hour
        is_business_hours = BUSINESS_HOUR_START <= hour < BUSINESS_HOUR_END
        
        if is_business_hours:
            # Always run during business hours (every 30 min)
            logger.info(f"[Smart Poll] Business hours run at {now.strftime('%H:%M')}")
            last_run['time'] = now
            job_func()
        else:
            # Off-hours: only run if 2+ hours since last run
            if last_run['time'] is None or (now - last_run['time']).total_seconds() >= 7200:
                logger.info(f"[Smart Poll] Off-hours run at {now.strftime('%H:%M')}")
                last_run['time'] = now
                job_func()
            else:
                logger.info(f"[Smart Poll] Off-hours skip at {now.strftime('%H:%M')} (last run: {last_run['time'].strftime('%H:%M')})")
    
    job = scheduler.add_job(smart_wrapper, IntervalTrigger(minutes=30), **kwargs)
    logger.info(f"Scheduled smart job: {job_func.__name__} (30min business / 2hr off-hours)")
    return job

def schedule_job(job_func, hours=24, **kwargs):
    """
    Schedules a recurring background job at a fixed interval.
    Kept for backward compatibility.
    """
    job = scheduler.add_job(job_func, 'interval', hours=hours, **kwargs)
    logger.info(f"Scheduled job {job_func.__name__} every {hours} hours.")
    return job

def schedule_weekly_job(job_func, day_of_week='fri', hour=16, minute=0, **kwargs):
    """
    Schedules a weekly job using CronTrigger.
    Default is Friday at 4:00 PM (16:00).
    """
    job = scheduler.add_job(job_func, CronTrigger(day_of_week=day_of_week, hour=hour, minute=minute), **kwargs)
    logger.info(f"Scheduled weekly job {job_func.__name__} for {day_of_week} at {hour:02d}:{minute:02d}.")
    return job

