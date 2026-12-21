import HalachaVerifier.Model

def opensMonday : HalachaVerifier.Formula :=
  .atom { id := 0, modality := .factual }

def opensTuesday : HalachaVerifier.Formula :=
  .atom { id := 1, modality := .factual }

def opensBothDays : HalachaVerifier.Formula :=
  .and opensMonday opensTuesday

theorem audit_step_later_writer_adds_tuesday :
    HalachaVerifier.Counterexample
      [HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual)]
      (HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual)) := by
  refine ⟨fun proposition => proposition = { id := 0, modality := .factual }, ?_, ?_⟩
  · exact ⟨rfl, True.intro⟩
  · simp [HalachaVerifier.Holds, opensTuesday, opensMonday,
      HalachaVerifier.Atom, HalachaVerifier.Modality.factual]

theorem audit_step_final_conclusion_under_added_premise :
    HalachaVerifier.Entails
      [HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual),
       HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual)]
      (HalachaVerifier.Formula.and
        (HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 0 HalachaVerifier.Modality.factual))
        (HalachaVerifier.Formula.atom (HalachaVerifier.Atom.mk 1 HalachaVerifier.Modality.factual))) := by
  intro valuation context
  rcases context with ⟨monday, tuesday, _⟩
  exact ⟨monday, tuesday⟩
