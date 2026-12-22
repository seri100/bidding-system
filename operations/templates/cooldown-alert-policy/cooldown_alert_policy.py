"""Recognize intentional cooldown exits without hiding unrelated failures."""
import re
def cooldown_only(text, return_code, nas_ok):
    if return_code != 1 or not nas_ok:
        return False
    fatals = re.findall(r'(?m)^.*\[FATAL\] (.*)$', text)
    if len(fatals) != 1 or not re.fullmatch(r'RateLimited: HTTP429 cooldown remaining=[1-9][0-9]*s', fatals[0]):
        return False
    if any(token in text for token in ('[ERROR]', '[ERR]', '[REQUEST_FAILED]', '[NAS_DATA_MISSING]', '[COLLECTION][COMPLETE]', '[MAIN] END')):
        return False
    # Only the known cooldown exception may be present in the traceback.
    exceptions = re.findall(r'(?m)^([\w.]+(?:Error|Exception|RateLimited)): ', text)
    return bool(exceptions) and all(name.split('.')[-1] == 'RateLimited' for name in exceptions)
