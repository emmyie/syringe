#!/bin/sh
# For a person: open the probe on your own desktop and click in it.
# Close the window to stop.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$here/../../.tools/env.sh"
"$here/make-ui.sh" "$here/out/ui-manual" "$here/probe"
cd "$here/out/ui-manual"
blood build --dev probe.main -o ../probe-manual
echo
echo "Right-click, middle-click and scroll in the window. Expect lines ending in:"
echo "  EV down 1, EV up 1 (right)   EV down 2, EV up 2 (middle)"
echo "  EV wheel N 0 (sideways)      EV wheel 0 N (up and down)"
exec ../probe-manual
