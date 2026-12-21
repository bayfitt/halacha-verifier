import HalachaVerifier.Examples

/-- The trusted challenge states the exact theorem a submitted proof must solve. -/
theorem mondayDoesNotEntailBothDays :
    HalachaVerifier.Counterexample
      [HalachaVerifier.Examples.libraryOpensMonday]
      HalachaVerifier.Examples.libraryOpensBothDays := by
  sorry
