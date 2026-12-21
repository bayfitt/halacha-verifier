import HalachaVerifier.Examples
import Lean.Data.Json.FromToJson

def main : IO Unit := do
  IO.println HalachaVerifier.Examples.report.compress
