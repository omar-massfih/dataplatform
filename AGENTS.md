# Engineering standards

Before changing code, follow the [design-and-implement skill](.agents/skills/design-and-implement/SKILL.md).

- Code is documentation. Extra documentation is not needed.
- Source and config contain no comments.
- Source contains no docstrings.
- Markdown exists only where it is explicitly allowed.
- Catch Exception only at the top.
- Catch an exception only where the program can recover.
- Complexity is the enemy. Fight it in every change.
- Working code is not enough. Keep the design simple.
- Modules should be deep. Hide work behind a small interface.
- Keep code that shares knowledge together.
- Pull complexity downward. Make the common case easy.
- Prefer general-purpose modules over special cases.
- Each layer should provide a different abstraction.
- Define errors and special cases out of existence.
- Design it twice. Keep the simpler design.
- Write for the reader. Choose precise names.
- Name modules and functions after the work they do.
- Split functions only to improve abstraction, not merely to reduce length.
- Be consistent with names, style, and patterns.
- Check if packages you use already solve what you are trying to implement
