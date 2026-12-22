# Synthetic Tuesday example

This package is a fictional logic exercise. It is not a halachic audit and does not name a real author, Rishon, work, or source.

The earlier fictional rule says that the library opens Monday. The claim file checks two models that both satisfy this premise:

- In the first model, the library opens Monday and is closed Tuesday. This refutes the conclusion that it opens both days.
- In the second model, the library opens on both Monday and Tuesday. This refutes the claim that it does not open both days.

Because the premise allows both possibilities, it neither proves nor contradicts the Tuesday claim. The later writer's Tuesday statement is an added premise with no demonstrated link from the earlier Monday statement. If the added premise is accepted, the conclusion that the library opens both days follows. This is an underdetermined link, not a contradiction. A contradiction means that premises which can hold together entail the negation of the conclusion. If the premises cannot all hold together, they are internally inconsistent.

The Lean theorem `audit_step_later_writer_adds_tuesday` uses `UnderDetermined`, which requires both model witnesses. A single Monday-open/Tuesday-closed counterexample would prove only that Monday does not entail both days; it would not establish that Tuesday remains possible.

Recreate and check the attachment with:

```sh
halacha-verifier package examples/library-gap --output /tmp/library-gap.zip --json
```
