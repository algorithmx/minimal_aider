import subprocess


def run_cmd(command, error_print=None, cwd=None):
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, cwd=cwd
        )
        return result.returncode, result.stdout + result.stderr
    except Exception as e:
        if error_print:
            error_print(str(e))
        return 1, str(e)
