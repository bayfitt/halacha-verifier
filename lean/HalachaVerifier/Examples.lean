import HalachaVerifier.Model
import Lean.Data.Json.FromToJson

namespace HalachaVerifier.Examples

/-- Fictional propositions used solely to test inference behavior. -/
def libraryMondayAtom : HalachaVerifier.Atom :=
  { id := 0, modality := .factual }
def libraryTuesdayAtom : HalachaVerifier.Atom :=
  { id := 1, modality := .factual }
def libraryOpensMonday : HalachaVerifier.Formula := .atom libraryMondayAtom
def libraryOpensTuesday : HalachaVerifier.Formula := .atom libraryTuesdayAtom
def libraryMustCloseTuesday : HalachaVerifier.Formula := .neg libraryOpensTuesday
def libraryOpensBothDays : HalachaVerifier.Formula :=
  .and libraryOpensMonday libraryOpensTuesday

def permissionAtom : HalachaVerifier.Atom :=
  { id := 7, modality := .permission }
def obligationAtom : HalachaVerifier.Atom :=
  { id := 7, modality := .obligation }

/-- A concrete fictional case where Monday is true and Tuesday is false. -/
def mondayOnly : HalachaVerifier.Valuation :=
  fun proposition => proposition = libraryMondayAtom

theorem mondayPremiseHolds :
    HalachaVerifier.Holds mondayOnly libraryOpensMonday := by
  rfl

theorem tuesdayConclusionFails :
    ¬ HalachaVerifier.Holds mondayOnly libraryOpensTuesday := by
  simp [HalachaVerifier.Holds, libraryOpensTuesday, mondayOnly,
    libraryTuesdayAtom, libraryMondayAtom]

theorem mondayDoesNotEntailBothDays :
    HalachaVerifier.Counterexample [libraryOpensMonday] libraryOpensBothDays := by
  refine ⟨mondayOnly, ?_, ?_⟩
  · exact ⟨mondayPremiseHolds, True.intro⟩
  · simp [HalachaVerifier.Holds, libraryOpensBothDays,
      libraryOpensMonday, libraryOpensTuesday, mondayOnly,
      libraryMondayAtom, libraryTuesdayAtom]

theorem mondayExtensionHasNoProofFromMondayAlone :
    ¬ HalachaVerifier.Entails [libraryOpensMonday] libraryOpensBothDays := by
  intro follows
  have result := follows mondayOnly
    ⟨mondayPremiseHolds, True.intro⟩
  exact tuesdayConclusionFails result.2

/-- When a checked source premise explicitly denies Tuesday opening, the
    conclusion that it opens Tuesday conflicts with that premise. -/
theorem explicitCloseRuleRefutesTuesdayOpening :
    HalachaVerifier.Refutes [libraryMustCloseTuesday] libraryOpensTuesday := by
  intro v h
  rcases h with ⟨hClose, _⟩
  exact hClose

theorem opposingPremisesHaveNoModel :
    ¬ HalachaVerifier.HasModel [libraryMustCloseTuesday, libraryOpensTuesday] := by
  intro existsModel
  rcases existsModel with ⟨v, h⟩
  rcases h with ⟨hClose, hOpen, _⟩
  exact hClose hOpen

theorem permissionDoesNotByItselfProveObligation :
    HalachaVerifier.Counterexample [.atom permissionAtom] (.atom obligationAtom) := by
  refine ⟨fun proposition => proposition = permissionAtom, ?_, ?_⟩
  · exact ⟨rfl, True.intro⟩
  · simp [HalachaVerifier.Holds, permissionAtom, obligationAtom]

def principalInference : HalachaVerifier.ArgumentStep where
  id := "monday-does-not-imply-tuesday"
  plainLanguage :=
    "Opening Monday alone does not entail that the library opens Tuesday."
  premises := [libraryOpensMonday]
  conclusion := libraryOpensBothDays
  sourceClaimIds := ["hypothetical-rule", "hypothetical-rishon-extension"]

def report : Lean.Json := Lean.Json.mkObj [
  ("schema", Lean.toJson ("halacha-verifier.logic-report.v1" : String)),
  ("toolchain", Lean.toJson ("leanprover/lean4:v4.37.1" : String)),
  ("cases", Lean.toJson #[Lean.Json.mkObj [
    ("id", Lean.toJson ("monday-extension" : String)),
    ("result", Lean.toJson ("checked-counterexample" : String)),
    ("model", Lean.Json.mkObj [
      ("open_monday", Lean.toJson true),
      ("open_tuesday", Lean.toJson false)
    ]),
    ("theorem", Lean.toJson ("HalachaVerifier.Examples.mondayDoesNotEntailBothDays" : String))
  ], Lean.Json.mkObj [
    ("id", Lean.toJson ("permission-is-not-obligation" : String)),
    ("result", Lean.toJson ("checked-counterexample" : String)),
    ("theorem", Lean.toJson
      ("HalachaVerifier.Examples.permissionDoesNotByItselfProveObligation" : String))
  ]]),
  ("limits", Lean.toJson #[
    "The formulas are hypothetical examples, not halachic rulings.",
    "Lean verifies the displayed formulas and proof terms.",
    "Text-to-formula correspondence requires a separately recorded source review.",
    "A failed source search alone is not a proof of non-entailment."
  ])
]

end HalachaVerifier.Examples
