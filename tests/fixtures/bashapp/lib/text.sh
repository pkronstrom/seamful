# Text helpers the tool and its plugins share.

# Upper-cases what it is given.
shout() { printf '%s\n' "$*" | tr '[:lower:]' '[:upper:]'; }

_trim() { printf '%s' "${1## }"; }

# Not called by anything.
whisper() { printf '%s\n' "$*" | tr '[:upper:]' '[:lower:]'; }
