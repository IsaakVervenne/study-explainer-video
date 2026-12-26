# Viewer profiles

Two short markdown files say **who** the video is for, so the user does not have to repeat it. They are **not** part of the skill, so the
skill can be shared and updated without anyone's personal context.

| Layer | File | Content | Applies |
|---|---|---|---|
| Base | `~/.study-explainer-video/profile.md` | Person, general knowledge, language, voice, summary style | Everywhere |
| Project | `explainer-video-profile.md` in the working folder or the nearest folder above it | Goal, context to connect to, extra knowledge, where files go | That folder and everything below it |

The project profile adds to the base profile and wins when they differ. Use only the nearest project profile: one in `courses/control/`
goes before one in `courses/`. The library also uses it: the folder that holds it becomes the topic of the videos below.

Copy the templates and fill them in:

- [../assets/profile-template.md](../assets/profile-template.md) for the base profile
- [../assets/project-profile-template.md](../assets/project-profile-template.md) for a project profile

## Questions when a profile is missing (in one message)

**Base:**
1. Who are you (study or role), and what do you already know well? Where are you less strong?
2. Which language for the videos, and which for summaries?
3. (Optional) Do you have a summary that you liked, as an example of the style?

**Project:**
1. What is it for: sorting papers, understanding papers, or revising lectures for an exam?
2. Is there a study, project or course to connect the videos to? What may not be said out loud?
3. Where should the videos go?

Then write the profile and say where it is.

## Example

- *Base:* second-year master's student in biology. Strong in genetics and lab methods, less in statistics. Videos in English, summaries in
  Dutch.
- *Project (thesis folder):* sort papers before reading them. The context is antibiotic resistance in soil bacteria. Explain statistics
  briefly. Do not mention the unpublished measurements.
