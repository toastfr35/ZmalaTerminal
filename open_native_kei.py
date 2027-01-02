"""Launch Astrid in the native terminal and report audio readiness without recording speech."""

from pathlib import Path
import argparse
import time

from zmala_terminal.common.main import Terminal
from zmala_terminal.experimental.astrid.settings import Phase, DEFAULT_MODEL, OPENAI_MODELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', choices=[*OPENAI_MODELS, 'mistral-5-flash'], default=DEFAULT_MODEL)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        '--compare', action='store_true', help='Compare lip sync on a recorded Brise sample'
    )
    mode.add_argument('--demo', action='store_true', help='Play the local automated French conversation')
    mode.add_argument('--live', action='store_true', help='Use GPT-Live 1.2 with Terra and Marin')
    mode.add_argument('--french-test', action='store_true')
    mode.add_argument('--audio-test', action='store_true')
    args = parser.parse_args()
    if args.live and args.model != DEFAULT_MODEL:
        parser.error('The live mode uses Terra for delegation.')
    app = Terminal(profile='native-kei')
    scene = app.assistant
    scene.demo = args.demo
    if args.demo:
        app.root.title('Zmala Terminal · Astrid · Conversation automatique')
        app.root.geometry('1200x780')
    scene.live = args.live
    scene.comparison = args.compare
    if args.compare:
        app.root.title('Zmala Terminal · Astrid · Synchronisation des lèvres')
        app.root.geometry('1200x780')
    if args.live:
        app.root.title('Zmala Terminal · GPT-Live 1.2')
    scene.reply_model = args.model
    scene.recognition = args.french_test
    scene.diagnostic = scene.recognition or args.audio_test
    out = Path(__file__).resolve().parent.parent / (
        'kei-live-check.txt' if args.live else 'kei-native-check.txt'
    )
    if not (args.compare or args.demo):
        out.write_text('Native terminal started\n')
    levels = set()
    start = time.monotonic()

    def begin():
        app.root.lift()
        app.root.focus_force()
        # Opening Calls never places a call or starts recording.
        app.render()
        if args.demo:
            scene.enter()
        elif not args.compare:
            app.root.after(25, check)

    def check():
        session = scene.session
        if args.live:
            if session and scene.last_pose:
                levels.add(scene.last_pose[1])
            if session and session.mic_active and scene.geometry:
                from zmala_terminal.experimental.astrid.session import LIVE_MODEL, BACKEND, VOICE

                out.write_text(
                    f'{LIVE_MODEL} | {BACKEND} | {VOICE}\n'
                    f'Microphone active: {session.mic_active}\n'
                    f'Presenter connected: {bool(scene.device)}\n'
                    f'Mouth levels: {sorted(levels)}\n'
                    f'Overruns: {session.audio.overruns}\n'
                    f'Playback underruns: {session.audio.underruns}\n'
                    f'Playback drops: {session.audio.output_drops}\n',
                    encoding='utf8',
                )
                if len(levels) > 3:
                    return
            elif scene.start_failed or (session and session.phase is Phase.FAILED):
                out.write_text('Live startup failed')
                return
            if time.monotonic() - start < 22:
                app.root.after(100, check)
            return
        if session and session.turn == 0 and session.phase is Phase.SPEAKING and scene.last_pose:
            levels.add(scene.last_pose[1])
        ready = session and session.mic_active and scene.geometry and session.greeting != 'pending'
        if not ready and not scene.start_failed and time.monotonic() - start < 22:
            app.root.after(25, check)
            return
        if not session:
            out.write_text('Assistant not active.\n')
            return
        out.write_text(
            f'Model: {session.cloud.model}\n'
            f'Microphone active: {session.mic_active}\n'
            f'Presenter connected: {bool(scene.device)}\n'
            f'Phase: {session.phase.name}\n'
            f'Greeting: {session.greeting}\n'
            f'Greeting mouth levels: {sorted(levels)}\n'
            f'Capture overruns: {session.overruns}\n'
            f'Diagnostic: {scene.diagnostic}, French test: {scene.recognition}\n',
            encoding='utf8',
        )

    app.root.after(800, begin)
    try:
        app.run()
    finally:
        app.close()


if __name__ == '__main__':
    main()
