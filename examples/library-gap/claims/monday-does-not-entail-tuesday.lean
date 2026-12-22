import HalachaVerifier.Model

open HalachaVerifier

def mondayAtom : Atom := { id := 0, modality := .factual }
def tuesdayAtom : Atom := { id := 1, modality := .factual }

def opensMonday : Formula := .atom mondayAtom
def opensTuesday : Formula := .atom tuesdayAtom
def opensBothDays : Formula := .and opensMonday opensTuesday

/-- The first model accepts Monday but rejects Tuesday. -/
def mondayOnly : Valuation := fun atom => atom = mondayAtom

/-- The second model accepts both days, so it satisfies Monday and Tuesday. -/
def bothDays : Valuation := fun atom => atom = mondayAtom ∨ atom = tuesdayAtom

theorem mondayOnlyIsCounterexample :
    Counterexample [opensMonday] opensTuesday := by
  refine ⟨mondayOnly, ?_⟩
  constructor
  · exact ⟨by rfl, True.intro⟩
  · simp [Holds, opensTuesday, mondayOnly, mondayAtom, tuesdayAtom]

theorem bothDaysArePossible :
    Counterexample [opensMonday] (.neg opensTuesday) := by
  refine ⟨bothDays, ?_⟩
  constructor
  · exact ⟨by simp [Holds, opensMonday, bothDays, mondayAtom, tuesdayAtom],
      True.intro⟩
  · simp [Holds, opensTuesday, bothDays, mondayAtom, tuesdayAtom]

/-- Monday alone leaves Tuesday open or closed: there is a model on each side
    of the Tuesday conclusion. This is a logical gap, not a contradiction. -/
theorem audit_step_later_writer_adds_tuesday :
    HalachaVerifier.UnderDetermined
      [HalachaVerifier.Formula.atom
        (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual)]
      (HalachaVerifier.Formula.atom
        (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual)) :=
  ⟨mondayOnlyIsCounterexample, bothDaysArePossible⟩

def audit_step_later_writer_adds_tuesday_status :
    CheckedResult [opensMonday] opensTuesday :=
  .gap audit_step_later_writer_adds_tuesday

theorem audit_step_final_conclusion_under_added_premise :
    HalachaVerifier.HasModel
        [HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual),
         HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual)] ∧
      HalachaVerifier.Entails
        [HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual),
         HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual)]
        (HalachaVerifier.Formula.and
          (HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual))
          (HalachaVerifier.Formula.atom
            (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual))) := by
  constructor
  · refine ⟨bothDays, ?_⟩
    simp [ContextHolds, Holds, opensMonday, opensTuesday, bothDays,
      mondayAtom, tuesdayAtom]
  · intro valuation context
    rcases context with ⟨monday, tuesday, _⟩
    exact ⟨monday, tuesday⟩
