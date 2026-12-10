import argparse
from . import __version__


def main():
    parser=argparse.ArgumentParser(description="Universal Watchdog desktop monitor")
    parser.add_argument('--version',action='version',version=f'Universal Watchdog {__version__}')
    parser.parse_args()
    from .app import main as launch
    launch()


if __name__ == '__main__':
    main()
