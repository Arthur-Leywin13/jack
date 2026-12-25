# The Christmas Code

An ASCII Christmas tree in 3D. Every cell is a letter, every letter lives in space. This is the code of the reel by Luca Radez, the same files that made it.

## Run it

You need a computer and [uv](https://docs.astral.sh/uv/), a free tool that runs Python. It downloads Python and everything else by itself, the first time.

Install uv on Mac or Linux:

    curl -LsSf https://astral.sh/uv/install.sh | sh

On Windows, in PowerShell:

    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

Then open a terminal in this folder:

    uv run render.py --still 18
    uv run render.py

The first command saves one frame, the second the whole reel: `christmas-tree.mp4`, 1080 x 1920, 30 fps, 20 seconds, with the music.

## Make it yours

    uv run render.py --words "HELLO ROME" --handle @you

Words: up to 15 characters, no accents. Everything else is in `christmas_tree.py`: change a colour, a number, a date in the score, and look at a still.

## What is inside

| File | What it does |
|---|---|
| `christmas_tree.py` | The scene, 270 lines. Where 1.5 million points live, their colour, their material and the note they are born on. It is the file you see scrolling in the reel. |
| `render.py` | The camera, the lights, the snow, the code panel and the video. |
| `shaders.py` | The part that runs on the graphics card. It turns the scene into letters. |
| `carol.m4a` | The music. |
| `PROMPTS.txt` | Two prompts for Claude Code: one runs it for you, one turns the tree into something else. |

## If it stops

- `uv: command not found`: close the terminal and open it again after installing uv.
- An error about OpenGL: the code needs a graphics card with OpenGL 4.1. Any Mac from the last ten years has it. It was made and tested on a Mac; on Windows and Linux it uses the same libraries, but I have not tested it there.
- Anything else: paste the error into Claude Code, in this folder.

## License

Code by Luca Radez, @luca_radez. The letters are JetBrains Mono, under the SIL Open Font License (`fonts/OFL.txt`).

Use it, change it, post what you make with it. Please don't sell these files as they are.
