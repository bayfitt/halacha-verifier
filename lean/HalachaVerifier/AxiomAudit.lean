import HalachaVerifier.Examples

/- The explicit axiom report is part of normal project builds. Lake's paranoid
   check separately rejects axioms beyond Lean's standard allowlist. -/
#print axioms HalachaVerifier.Examples.mondayDoesNotEntailBothDays
#print axioms HalachaVerifier.Examples.permissionDoesNotByItselfProveObligation
#print axioms HalachaVerifier.Examples.explicitCloseRuleRefutesTuesdayOpening
#print axioms HalachaVerifier.Examples.opposingPremisesHaveNoModel
