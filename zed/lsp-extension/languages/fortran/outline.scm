; Fortran outline: Zed's outline panel, breadcrumbs and sticky scroll. nvim's
; context.scm shows the enclosing program unit, procedure and type at the top
; of the window; Zed takes sticky headers from these items. Program units,
; procedures, interfaces and types, and named constructs (`outer: do`,
; `lbl: if`, a named `block`), the ones `cycle`/`exit` and the eye look for.
; Unnamed loops and ifs are left out: they would crowd the outline panel.

(program
  (program_statement
    "program" @context
    (name) @name)) @item

(module
  (module_statement
    "module" @context
    (name) @name)) @item

(submodule
  (submodule_statement
    "submodule" @context
    (name) @name)) @item

; `block data` is two "blockdata" tokens, `blockdata` one.
(block_data
  (block_data_statement
    "blockdata"+ @context
    (name) @name)) @item

; `module subroutine` / `module function` (a separate module procedure)
; keep their `module`; other prefixes (`pure`, a type) stay out.
(subroutine
  (subroutine_statement
    (procedure_qualifier
      "module" @context)?
    "subroutine" @context
    name: (name) @name)) @item

(function
  (function_statement
    (procedure_qualifier
      "module" @context)?
    "function" @context
    name: (name) @name)) @item

(module_procedure
  (module_procedure_statement
    "module" @context
    "procedure" @context
    name: (name) @name)) @item

; Unnamed (`abstract interface`) as well: the procedures it declares are items.
(interface
  (interface_statement) @name) @item

(derived_type_definition
  (derived_type_statement
    "type" @context
    (type_name) @name)) @item

(enum
  (enum_statement) @name) @item

(enumeration_type
  (enumeration_type_statement
    "enumeration" @context
    "type" @context
    (type_name) @name)) @item

; A named construct: its name (`outer`) and keyword. `select case` and its
; kin have no keyword token a query can name, only the name.
(do_loop_statement
  (block_label_start_expression
    "label" @name)
  .
  "do" @context) @item

(if_statement
  (block_label_start_expression
    "label" @name)
  .
  "if" @context) @item

(block_construct
  (block_label_start_expression
    "label" @name)
  .
  "block" @context) @item

(associate_statement
  (block_label_start_expression
    "label" @name)
  .
  "associate" @context) @item

(select_case_statement
  (block_label_start_expression
    "label" @name)) @item

(select_rank_statement
  (block_label_start_expression
    "label" @name)) @item

(select_type_statement
  (block_label_start_expression
    "label" @name)) @item
