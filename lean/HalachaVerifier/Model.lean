namespace HalachaVerifier

/-- Normative status stays part of an atom's identity. The core does not infer
    that permission, obligation, prohibition, exception, and uncertainty are
    interchangeable. -/
inductive Modality where
  | factual
  | obligation
  | prohibition
  | permission
  | exempted
  | exception
  | uncertain
  | other
  deriving Repr, DecidableEq

structure Atom where
  id : Nat
  modality : Modality
  deriving Repr, DecidableEq

/-- A propositional language. Atom identifiers are local to one formalization.
    They carry no built-in claim about a text or a real-world case. -/
inductive Formula where
  | atom : Atom → Formula
  | truth : Formula
  | falsity : Formula
  | neg : Formula → Formula
  | and : Formula → Formula → Formula
  | or : Formula → Formula → Formula
  | imp : Formula → Formula → Formula
  deriving Repr, DecidableEq

abbrev Valuation := Atom → Prop

def Holds (v : Valuation) : Formula → Prop
  | .atom i => v i
  | .truth => True
  | .falsity => False
  | .neg p => ¬ Holds v p
  | .and p q => Holds v p ∧ Holds v q
  | .or p q => Holds v p ∨ Holds v q
  | .imp p q => Holds v p → Holds v q

def ContextHolds (v : Valuation) : List Formula → Prop
  | [] => True
  | p :: rest => Holds v p ∧ ContextHolds v rest

/-- This asks only whether the conclusion follows from the formulas supplied.
    It does not claim that those formulas faithfully transcribe a source. -/
def Entails (context : List Formula) (conclusion : Formula) : Prop :=
  ∀ v : Valuation, ContextHolds v context → Holds v conclusion

/-- An explicit model of a logical gap in a finite argument. -/
def Counterexample (context : List Formula) (conclusion : Formula) : Prop :=
  ∃ v : Valuation, ContextHolds v context ∧ ¬ Holds v conclusion

def HasModel (context : List Formula) : Prop :=
  ∃ v : Valuation, ContextHolds v context

def Refutes (context : List Formula) (conclusion : Formula) : Prop :=
  Entails context (.neg conclusion)

/-- A genuine logical gap has models on both sides: the premises permit the
    conclusion and also permit its negation. A single counterexample proves
    only non-entailment; it does not show that the premises leave the matter
    undecided. -/
def UnderDetermined (context : List Formula) (conclusion : Formula) : Prop :=
  Counterexample context conclusion ∧ Counterexample context (.neg conclusion)

theorem modusPonens (p q : Formula) :
    Entails [p, .imp p q] q := by
  intro v h
  rcases h with ⟨hp, hrule, _⟩
  exact hrule hp

/-- Source references are citation pointers. No source text is embedded in the
    public artifact by this type. -/
structure SourceReference where
  work : String
  location : String
  edition : String
  publicUrl : Option String := none
  deriving Repr, DecidableEq

inductive HistoricalLayer where
  | chazal
  | geonim
  | rishonim
  | acharonim
  | contemporary
  | auditorAssumption
  deriving Repr, DecidableEq

inductive ClaimRole where
  | explicitSourceStatement
  | reportedOpinion
  | interpretation
  | caseClassification
  | addedPremise
  | inference
  | conclusion
  deriving Repr, DecidableEq

inductive TextReview where
  | pending
  | agrees
  | contested
  | inaccessible
  deriving Repr, DecidableEq

/-- Formal symbols are indexed separately from prose and citations. -/
structure AtomicClaim where
  id : String
  plainLanguage : String
  proposition : Formula
  layer : HistoricalLayer
  role : ClaimRole
  sources : List SourceReference := []
  textReview : TextReview := .pending
  deriving Repr

structure ArgumentStep where
  id : String
  plainLanguage : String
  premises : List Formula
  conclusion : Formula
  sourceClaimIds : List String
  deriving Repr

/-- A normative rule keeps the triggering conditions, kind of norm, and
    source links explicit. Its formula is conditional and does not bake in a
    universal exception or priority policy. -/
structure NormativeRule where
  id : String
  condition : Formula
  modality : Modality
  target : Atom
  modalityMatchesTarget : target.modality = modality
  sourceClaimIds : List String
  exceptionClaimIds : List String := []
  deriving Repr

def NormativeRule.asFormula (r : NormativeRule) : Formula :=
  .imp r.condition (.atom r.target)

inductive RelationKind where
  | supports
  | interprets
  | addsPremise
  | appliesException
  | outranks
  | challenges
  deriving Repr, DecidableEq

/-- Historical links and priority statements are recorded in the argument
    graph. The checker does not choose a halachic priority convention. -/
structure ClaimRelation where
  fromClaimId : String
  toClaimId : String
  kind : RelationKind
  source : Option SourceReference := none
  deriving Repr

/-- A logical result about the supplied formulas. Support and conflict require
    satisfiable premises, so vacuous entailment from inconsistent premises is
    not mislabeled as either. A gap requires models for both the conclusion
    and its negation. These constructors do not certify that formulas faithfully
    transcribe a source; that remains a separate evidence-review question. -/
inductive CheckedResult (premises : List Formula) (conclusion : Formula) where
  | supported : HasModel premises → Entails premises conclusion → CheckedResult premises conclusion
  | gap : UnderDetermined premises conclusion → CheckedResult premises conclusion
  | conflict : HasModel premises → Refutes premises conclusion → CheckedResult premises conclusion
  | inconsistent : ¬ HasModel premises → CheckedResult premises conclusion

/-- Fidelity is an evidence-review question. A theorem about `Formula` cannot
    establish that the chosen proposition matches Hebrew/Aramaic wording. -/
def FormalizationMatchesText (claim : AtomicClaim) : Prop :=
  claim.textReview = .agrees

end HalachaVerifier
