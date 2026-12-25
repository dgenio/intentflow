from h import *
def T(s): print("\n=====", s)
T("52. field names that collide with Python's object protocol")
d=project("record R { a: int, __eq__: int }\nfn f() -> bool { return R { a: 1, __eq__: 5 } == R { a: 1, __eq__: 5 } }"); cli(d,"check"); cli(d,"call","f")
T("53. a row that can only go round in circles is not reported")
d=project("""
enum State { waiting, trying, done }
table Job {
  state: State = waiting
  lost: bool = false
  flow state: waiting -> trying, trying -> waiting | done
}
effect send(job: ref Job) -> ok | declined
operation create() { insert Job {} }
operation start(job: ref Job) can send {
  require job.state == waiting else bad
  job.state = trying
  require not job.lost else given_up
  perform send(job: job) {
    ok { job.state = done }
    declined { job.state = waiting }
    unknown { job.lost = true }
  }
}
operation back(job: ref Job) { require job.state == trying else bad
  job.state = waiting }
operation again(job: ref Job) { require job.state == waiting and job.lost else bad
  job.state = trying }
""",explore={}); cli(d,"check")
T("54. numbers of any size")
d=project("fn f(x: int) -> int { return x * x }"); cli(d,"call","f",'{"x": 1'+"0"*4400+'}')
