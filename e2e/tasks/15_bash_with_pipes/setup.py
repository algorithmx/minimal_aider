import sys
from pathlib import Path

workdir = Path(sys.argv[1])

(workdir / "data.txt").write_text("""\
INFO: Server started successfully
ERROR: Failed to connect to database
INFO: User login: alice
WARNING: Disk usage at 85%
ERROR: Timeout on request #12345
INFO: Backup completed
DEBUG: Cache miss for key user:42
error: invalid config value for 'port'
INFO: Shutting down gracefully
ERROR: Out of memory in worker process
WARNING: Retry attempt 3 of 5
INFO: Health check passed
debug: error handling middleware loaded
ERROR: Permission denied on /var/log/app
INFO: Request served in 45ms
""")
