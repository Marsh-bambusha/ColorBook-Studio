import sys

from studio.__main__ import main

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        from studio.smoke import run
        run(sys.argv[2])
    else:
        main()
