---
name: design-and-implement
description: Design and write code that reduces system complexity. Use when adding a feature, fixing a bug, refactoring code, or reviewing a change.
---

# Design and implement

Follow the repository's `AGENTS.md`. Use the following steps to keep the code readable and the interfaces small.

## 1. Read the existing code

- Read the affected modules, their callers, and their tests.
- Identify the required behavior and the contracts that must remain valid.
- Find the module that owns each design decision.
- Check whether an existing library or module already supports the required behavior.

## 2. Choose the design

Compare at least two designs when the change affects an interface, module boundary, or data representation. Compare what callers must know, where changes must be made, and how much code a reader must understand. Choose the design with the lowest overall complexity.

- Design deep modules: hide substantial work behind a small interface.
- Make common operations require fewer arguments and fewer decisions.
- Keep implementation details inside the module that owns them. Accept a more involved implementation when the interface becomes simpler.
- Keep code that depends on the same design decision together.
- Make modules general enough for related uses. Do not add options for unproven requirements.
- Separate general-purpose mechanisms from application-specific rules.
- Give each layer a distinct abstraction. Remove layers that only forward calls.
- Combine code when the combined interface is simpler or the code shares knowledge.
- Split code when each part has a clear responsibility. Do not split a function solely because of its length.

## 3. Write the code

- Implement one coherent abstraction at a time. Avoid feature-specific patches that spread the same rule across modules.
- Keep existing behavior unless the requirement changes it.
- Improve the design as you work. Keep each improvement within the scope of the change.
- Name functions, modules, and variables after their purpose.
- Use types to make contracts explicit where the type expresses a real guarantee.
- Write code in the order a reader needs to understand it. Avoid unnecessary indirection.
- If the repository permits comments, document nonobvious intent, constraints, and guarantees. Do not repeat the code or expose private implementation details in interface documentation.

## 4. Reduce error handling

- Define valid boundary cases as normal results. For example, deleting an absent file can count as success when the contract only requires the file to be absent afterward.
- Recover from errors inside the module that can resolve them.
- Let other exceptions propagate. Catch them at a boundary that can handle or report them.
- Centralize identical error handling.
- Stop when the program cannot guarantee correct results. Do not turn a real failure into a successful empty result.

## 5. Review the diff

Check the code and affected callers for the following design problems:

- Shallow module: the interface requires almost as much knowledge as the implementation.
- Information leakage: several modules depend on the same design decision.
- Temporal decomposition: module boundaries follow execution order instead of shared knowledge.
- Overexposure: callers must understand rare cases to perform common operations.
- Pass-through method: a method forwards a call without adding a useful abstraction.
- Repetition: several places implement the same nontrivial rule.
- Special-general mixture: reusable code depends on application-specific rules.
- Conjoined methods: a reader must understand both methods to understand either one.
- Redundant comment: a comment repeats facts that the code already states.
- Leaky interface documentation: an interface description exposes details that callers do not need.
- Vague name: a name does not identify the entity's purpose.
- Hard-to-pick name: no precise name fits the entity's responsibility.
- Hard-to-describe interface: the contract requires many rules or exceptions.
- Nonobvious code: a reader must investigate unrelated code to understand the behavior.

Treat each problem as a reason to inspect the design. Change the code only when the change reduces overall complexity.

## 6. Verify the change

- Test the new behavior through its public interface. Test relevant boundary cases and failures.
- Do not preserve a worse design to keep existing tests unchanged. Rewrite tests that depend on obsolete implementation details.
- Preserve assertions about required behavior. Treat a failing contract test as evidence of a regression, not a reason to weaken the test.
- Run applicable repository checks, lint, type checks, and tests.
- Review the final diff. Remove unnecessary code and verify that callers still satisfy the contract.
- Report what changed, why the design is simpler, which checks passed, and what remains unverified.
