from h import *
def T(s): print("\n=====", s)
T("26. a seed with three rows switches exploration off")
P = """
table T { n: int = 0 }
operation make() { insert T {} }
operation bump(t: ref T) { t.n += 1 }
invariant small: all t in T: t.n < 2
"""
for k in (0, 1, 2, 3):
    d = project(P, explore={"seed": [{"call": "make", "args": {}}] * k}); cli(d, "check")
T("27. stuck: livelock is not seen; undone move counts")
P = """
enum State { waiting, trying, done }
table Job {
  state: State = waiting
  asking: bool = false
  flow state: waiting -> trying, trying -> waiting | done
}
effect send(job: ref Job) -> ok | declined
operation create() { insert Job {} }
operation take(job: ref Job) can send {
  require job.state == waiting else bad
  job.state = trying
  require not job.asking else busy
  job.asking = true
  perform send(job: job) {
    ok { job.state = done  
 job.asking = false }
    declined { job.state = waiting
 job.asking = false }
    unknown { job.state = waiting }
  }
}
"""
d = project(P, explore={}); cli(d, "check")
P2 = """
enum State { waiting, trying, done }
table Job {
  state: State = waiting
  mark: bool = false
  flow state: waiting -> trying, trying -> waiting | done
}
effect send(job: ref Job) -> ok | declined
operation create() { insert Job {} }
operation start(job: ref Job) can send {
  require job.state == waiting else bad
  job.state = trying
  job.mark = true
  perform send(job: job) {
    ok { job.mark = false }
    declined { job.mark = false }
    unknown { }
  }
}
operation back(job: ref Job) { require job.state == trying else bad
  job.state = waiting }
operation finish(job: ref Job) { require job.state == trying and not job.mark else bad
  job.state = done }
"""
d = project(P2, explore={}); cli(d, "check")
P3 = """
enum State { open, closed }
table Job { state: State = open
  flow state: open -> closed }
operation create() { insert Job {} }
operation close(job: ref Job, code: int) {
  job.state = closed
  require code == 4711 else wrong_code
}
"""
d = project(P3, explore={}); cli(d, "check")
d = project(P3.replace("  job.state = closed\n  require code == 4711 else wrong_code","  require code == 4711 else wrong_code\n  job.state = closed"), explore={}); cli(d, "check")
T("28. rollback removes a rule and a draft without a word; note after rename")
P = """
table T { n: int = 0 }
operation make() { insert T {} }
operation bump(t: ref T) { t.n += 1 }
"""
d = project(P); cli(d,"edit",stdin="add invariant pos: all t in T: t.n >= 0"); rev=json.loads(sorted((d/"history").glob("0000*"))[0].read_text())["revision"]
cli(d,"note","assumption","counts calls","--about","bump"); cli(d,"edit",stdin="rename bump raise_it"); cli(d,"status")
cli(d,"edit",stdin="set raise_it/s1 1 => -1"); cli(d,"rollback",rev); cli(d,"overview"); cli(d,"diff")
