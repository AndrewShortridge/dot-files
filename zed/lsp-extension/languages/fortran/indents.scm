; Free-form Fortran indentation, nvim-treesitter's indents.scm intent for every
; block construct: a body is one level in, its `end ...` line back at the
; opener's level. Zed indents the lines between an @indent node's first row
; and the row of its @end, so each pattern needs the construct's own end
; statement: a one-line `if (x) y = 1` or `where (m) a = 0`, which has none,
; indents nothing. Once the `end` parses, these hold across blank lines and
; put an `end` under its opener; config.toml's regexes do the rest (see there).

; Program units. A bare `end` (`end` alone closes one) stays in the body: it
; parses as the unit's end while `end_value`, `endpoint` or `ending` is typed
; at the unit's top level, and the outdent of its third letter stuck (see
; config.toml). Fortitude's unnamed-end-statement asks for the named form,
; which outdents.
([
  (module
    (end_module_statement) @end)
  (submodule
    (end_submodule_statement) @end)
  (program
    (end_program_statement) @end)
  (block_data
    (end_block_data_statement) @end)
  (subroutine
    (end_subroutine_statement) @end)
  (function
    (end_function_statement) @end)
  (module_procedure
    (end_module_procedure_statement) @end)
] @indent
  (#not-match? @end "(?i)^end\\s*$"))

([
  (module
    (end_module_statement) @_end)
  (submodule
    (end_submodule_statement) @_end)
  (program
    (end_program_statement) @_end)
  (block_data
    (end_block_data_statement) @_end)
  (subroutine
    (end_subroutine_statement) @_end)
  (function
    (end_function_statement) @_end)
  (module_procedure
    (end_module_procedure_statement) @_end)
] @indent
  (#match? @_end "(?i)^end\\s*$"))

(interface
  (end_interface_statement) @end) @indent

(derived_type_definition
  (end_type_statement) @end) @indent

(enum
  (end_enum_statement) @end) @indent

(enumeration_type
  (end_enumeration_type_statement) @end) @indent

(if_statement
  (end_if_statement) @end) @indent

(do_loop_statement
  (end_do_loop_statement) @end) @indent

(where_statement
  (end_where_statement) @end) @indent

(forall_statement
  (end_forall_statement) @end) @indent

(select_case_statement
  (end_select_statement) @end) @indent

(select_type_statement
  (end_select_statement) @end) @indent

(select_rank_statement
  (end_select_statement) @end) @indent

(block_construct
  (end_block_construct_statement) @end) @indent

(associate_statement
  (end_associate_statement) @end) @indent

(coarray_critical_statement
  (end_coarray_critical_statement) @end) @indent

(coarray_team_statement
  (end_coarray_team_statement) @end) @indent

; A labelled end (`20 end if`): the label sits before the end statement, so the
; @end above leaves the range open past the line's indent, and the next line
; (an outer `else`, `case default`) stopped at the closed construct's level,
; one too deep. @outdent ends the innermost range at the label instead.
; Grammar d738334 parses a labelled end only for these constructs (the others
; are ERROR, and labels cannot occur in interface, type or enum); a labelled
; DO's `10 end do` is end_do_label_statement, which no range covers.
((statement_label) @outdent
  .
  [
    (end_if_statement)
    (end_do_loop_statement)
    (end_select_statement)
    (end_forall_statement)
  ])
