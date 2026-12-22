import HalachaVerifier.Model

open HalachaVerifier

namespace HalachaVerifier.ModelClassificationExamples

/-- Fictional propositions used only to check the result classification. -/
def libraryMondayAtom : Atom := { id := 0, modality := .factual }
def libraryTuesdayAtom : Atom := { id := 1, modality := .factual }

def opensMonday : Formula := .atom libraryMondayAtom
def opensTuesday : Formula := .atom libraryTuesdayAtom
def opensBothDays : Formula := .and opensMonday opensTuesday
def closesTuesday : Formula := .neg opensTuesday

def mondayOnly : Valuation := fun atom => atom = libraryMondayAtom
def bothDays : Valuation := fun atom =>
  atom = libraryMondayAtom ∨ atom = libraryTuesdayAtom

/-- Monday alone permits a valuation in which Tuesday is closed. -/
theorem mondayOnlyIsCounterexample :
    Counterexample [opensMonday] opensBothDays := by
  refine ⟨mondayOnly, ?_⟩
  constructor
  · exact ⟨by rfl, True.intro⟩
  · simp [Holds, opensBothDays, opensMonday, opensTuesday,
      mondayOnly, libraryMondayAtom, libraryTuesdayAtom]

/-- The same Monday premise also permits a valuation in which both days open. -/
theorem bothDaysArePossible :
    Counterexample [opensMonday] (.neg opensBothDays) := by
  refine ⟨bothDays, ?_⟩
  constructor
  · exact ⟨by simp [Holds, opensMonday, bothDays,
      libraryMondayAtom, libraryTuesdayAtom], True.intro⟩
  · simp [Holds, opensBothDays, opensMonday, opensTuesday, bothDays,
      libraryMondayAtom, libraryTuesdayAtom]

/-- With witnesses on both sides, adding Tuesday is a genuine gap. -/
theorem mondayExtensionIsUnderDetermined :
    UnderDetermined [opensMonday] opensBothDays :=
  ⟨mondayOnlyIsCounterexample, bothDaysArePossible⟩

def mondayExtensionIsGapStatus :
    CheckedResult [opensMonday] opensBothDays :=
  .gap mondayExtensionIsUnderDetermined

def mondaySupportIsNonVacuous :
    CheckedResult [opensMonday] opensMonday := by
  apply CheckedResult.supported
  · refine ⟨mondayOnly, ?_⟩
    exact ⟨by rfl, True.intro⟩
  · intro _ context
    exact context.1

/-- An explicit encoded implication makes the Tuesday conclusion follow.
    This shows the difference between a missing link and a supplied rule. -/
theorem explicitRuleEntailsTuesday :
    Entails [opensMonday, .imp opensMonday opensTuesday] opensTuesday :=
  modusPonens opensMonday opensTuesday

def explicitRuleSupportsTuesday :
    CheckedResult [opensMonday, .imp opensMonday opensTuesday] opensTuesday := by
  apply CheckedResult.supported
  · refine ⟨bothDays, ?_⟩
    simp [ContextHolds, Holds, opensMonday, opensTuesday, bothDays,
      libraryMondayAtom, libraryTuesdayAtom]
  · exact explicitRuleEntailsTuesday

/-- An explicit premise that Tuesday is closed refutes Tuesday opening. -/
def explicitClosureIsConflict :
    CheckedResult [closesTuesday] opensTuesday := by
  apply CheckedResult.conflict
  · refine ⟨fun _ => False, ?_⟩
    exact ⟨by simp [Holds, closesTuesday, opensTuesday], True.intro⟩
  · intro _ context
    exact context.1

theorem opposingPremisesAreInconsistent :
    ¬ HasModel [opensTuesday, closesTuesday] := by
  intro model
  rcases model with ⟨valuation, context⟩
  rcases context with ⟨opens, rest⟩
  rcases rest with ⟨closes, _⟩
  exact closes opens

def inconsistentPremisesHaveTheirOwnStatus :
    CheckedResult [opensTuesday, closesTuesday] opensTuesday :=
  .inconsistent opposingPremisesAreInconsistent

end HalachaVerifier.ModelClassificationExamples
