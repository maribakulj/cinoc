"""Point 2 : deux processus ouvrent le même cache neuf en même temps (deux
`cinoc run --resume-dir` lancés ensemble, ou deux workers web sur une même archive) :
le marqueur `cache.json` est écrit sans écriture atomique, et `binaries.json` sert
de témoin du format 3 -> course."""
import multiprocessing as mp, sys, tempfile, time, json
from pathlib import Path
def worker(base, barrier, q):
    from cinoc.app.resume import ResumeStore, CacheFormatError
    barrier.wait()
    try:
        s = ResumeStore(Path(base))
        s.record_binaries({"tesseract:fra": {"tesseract": "5.3.4"}})
        q.put("ok")
    except CacheFormatError as e:
        q.put("CacheFormatError: " + str(e)[-140:])
if __name__ == "__main__":
    from collections import Counter
    tally = Counter()
    for k in range(60):
        base = tempfile.mkdtemp() + "/cache"
        n = 6; b = mp.Barrier(n); q = mp.Queue()
        ps = [mp.Process(target=worker, args=(base, b, q)) for _ in range(n)]
        [p.start() for p in ps]; [p.join() for p in ps]
        for _ in range(n): m = q.get(); tally[m[:150]] += 1
    print(tally)
