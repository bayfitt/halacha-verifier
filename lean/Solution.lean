import HalachaVerifier.Examples

theorem mondayDoesNotEntailBothDays :
    HalachaVerifier.Counterexample
      [HalachaVerifier.Examples.libraryOpensMonday]
      HalachaVerifier.Examples.libraryOpensBothDays :=
  HalachaVerifier.Examples.mondayDoesNotEntailBothDays
