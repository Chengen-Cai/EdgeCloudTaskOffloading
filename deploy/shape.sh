#!/bin/sh
# Inside a dedicated node container only. Match the other server's IP, never the phone.
set -eu
case "$M0_NODE" in A) peer=node-b;; B) peer=node-a;; *) exit 2;; esac
ip=$(getent ahostsv4 "$peer" | awk 'NR==1 {print $1}')
test -n "$ip"
dev=$(ip route get "$ip" | awk '{for(i=1;i<=NF;i++) if($i=="dev") print $(i+1)}' | head -1)
test -n "$dev"
test "$dev" != lo
case "$1" in
 normal) if tc qdisc show dev "$dev" | grep -q 'prio 13:'; then tc qdisc del dev "$dev" root handle 13:; fi;;
 medium|strict)
  case "$1" in medium) rate=20mbit;; strict) rate=4mbit;; esac
  tc qdisc replace dev "$dev" root handle 13: prio bands 3 priomap 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
  tc qdisc replace dev "$dev" parent 13:3 handle 130: tbf rate "$rate" burst 32kb latency 200ms
  tc filter replace dev "$dev" parent 13: protocol ip priority 1 u32 match ip dst "$ip/32" flowid 13:3;;
 *) exit 2;;
esac
tc -s qdisc show dev "$dev"
if [ "$1" != normal ]; then tc filter show dev "$dev" parent 13:; fi
