# Shared by setup.sh and start.sh. Values in .env.local are literal NAME=value entries, never shell code.
load_env() {
  local file="$1" line name number=0
  [ -f "$file" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    number=$((number + 1))
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#.*)?$ ]] && continue
    if ! [[ "$line" =~ ^[A-Z_][A-Z_0-9]*= ]]; then
      echo "Invalid .env.local entry on line $number. Use NAME=value without shell commands." >&2
      return 1
    fi
    name="${line%%=*}"
    line="${line#*=}"
    line="${line#"${line%%[![:space:]]*}"}"
    export "$name=${line%"${line##*[![:space:]]}"}"
  done < "$file"
}
