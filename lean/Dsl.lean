namespace Dante
/-- Figures of the canto: a closed list, so a misspelt name does not compile. -/
inductive Figure | narrator | Virgilio | Arpie | Troiani | PierDellaVigna | souls
deriving Repr, DecidableEq
inductive Role | subj | obj | to
deriving Repr, DecidableEq

structure Pos where
  line : Nat
  token : Nat
deriving Repr, DecidableEq

/-- Where an event holds. Contexts nest. -/
inductive Context
  | narration
  | speech (speaker : Figure) (within : Context)
  | negated (within : Context)
deriving Repr, DecidableEq

structure Event where
  pos : Pos
  verb : String
  args : List (Role × Figure)
  context : Context
deriving Repr

declare_syntax_cat darg
syntax ident ":" (ident) : darg
syntax "event " num noWs "/" noWs num str "(" darg,* ")" " in " term : term
macro_rules
  | `(event $l/$t $v ( $[$r:ident : $f:ident],* ) in $c) => do
    let rs := r.map fun x => Lean.mkIdentFrom x (`Dante.Role ++ x.getId)
    let fs := f.map fun x => Lean.mkIdentFrom x (`Dante.Figure ++ x.getId)
    `(({ pos := ⟨$l, $t⟩, verb := $v, args := [$[($rs, $fs)],*], context := $c } : Event))

open Context
def pier := speech .PierDellaVigna narration

def canto13 : List Event := [
  -- che cacciar de le Strofade i Troiani
  event 11/2 "cacciare" (subj: Arpie, obj: Troiani) in narration,
  -- Come l'altre verrem per nostre spoglie
  event 103/4 "venire" (subj: souls) in pier,
  -- ma non però ch'alcuna sen rivesta
  event 104/7 "rivestire" (subj: souls) in negated pier ]

/-- What the poem itself tells, as against what a figure says or denies. -/
def Context.told : Context → Bool
  | narration => true
  | _ => false

def Event.arg (e : Event) (r : Role) : Option Figure := e.args.lookup r

def label : String → Option String
  | "cacciare" => some "chases"
  | _ => none

/-- Relations with the verse they rest on. -/
def relations (es : List Event) : List (Figure × String × Figure × Pos) :=
  es.filterMap fun e => do return (← e.arg .subj, ← label e.verb, ← e.arg .obj, e.pos)

#eval relations canto13
#guard (canto13.filter (·.context.told)).length == 1

/-- Meaning of the facts: in any reading `holds` of bare events, only what is told is asserted. -/
def Asserted (holds : Event → Prop) (es : List Event) : Prop := ∀ e ∈ es, e.context.told → holds e

/-- A denial inside a speech never becomes a claim of the poem, whatever the event is. -/
theorem negated_not_told (c : Context) : (negated c).told = false := rfl
end Dante
