#!/bin/sh
# make-signing-key.sh - make the key that signs Personal OS updates.
#
# Run this once, on a computer you trust, and keep what it prints:
#
#   personal-os-archive.asc   the PUBLIC key. It is put in the image
#                             (image/update/personal-os-archive.asc) and lets every
#                             computer check that an update is yours.
#   secret-key.asc            the SECRET key. Anyone who has it can send updates to
#                             every computer, so it goes only into the repository's
#                             secrets (the name UPDATE_SIGNING_KEY, used by the
#                             workflow "Publish a Personal OS update"), and then
#                             into a safe place of your own; delete every other copy.
#
# Usage: make-signing-key.sh DIR      (DIR is made; it must not exist yet)
set -eu
PROG=make-signing-key.sh
[ $# -eq 1 ] || { echo "usage: $PROG DIR" >&2; exit 2; }
DIR=$1
[ ! -e "$DIR" ] || { echo "$PROG: $DIR exists already; refusing to touch it" >&2; exit 1; }
command -v gpg >/dev/null 2>&1 || { echo "$PROG: gpg is not installed" >&2; exit 1; }
umask 077
mkdir -p "$DIR/home"
chmod 0700 "$DIR/home"
gpg --homedir "$DIR/home" --batch --pinentry-mode loopback --passphrase '' \
  --quick-generate-key "Personal OS updates <updates@personal-os.invalid>" ed25519 sign never >/dev/null 2>&1
FPR=$(gpg --homedir "$DIR/home" --batch --list-secret-keys --with-colons 2>/dev/null | awk -F: '$1 == "fpr" { print $10; exit }')
[ -n "$FPR" ] || { echo "$PROG: the key was not made" >&2; exit 1; }
gpg --homedir "$DIR/home" --batch --armor --export "$FPR" > "$DIR/personal-os-archive.asc"
gpg --homedir "$DIR/home" --batch --pinentry-mode loopback --passphrase '' --armor --export-secret-keys "$FPR" > "$DIR/secret-key.asc"
echo "key $FPR made in $DIR"
echo "public key:  $DIR/personal-os-archive.asc   (commit it as image/update/personal-os-archive.asc)"
echo "secret key:  $DIR/secret-key.asc            (store it as the secret UPDATE_SIGNING_KEY, then keep it safe)"
