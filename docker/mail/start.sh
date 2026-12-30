#!/bin/sh
# Configure Postfix and the DKIM signature for MAIL_DOMAIN, then start them.
set -eu

case ${MAIL_DOMAIN:-} in
    '' | *[!a-z0-9.-]* | .* | -* | *..*)
        echo "MAIL_DOMAIN must be your domain, such as my-domain.org" >&2
        exit 1
        ;;
esac
host=${MAIL_HOST:-mail.$MAIL_DOMAIN}
selector=worldincontext
key=/etc/dkimkeys/$MAIL_DOMAIN

if [ ! -f "$key/$selector.private" ]; then
    mkdir -p "$key"
    opendkim-genkey --bits=2048 --domain="$MAIL_DOMAIN" --selector="$selector" --directory="$key"
fi
chown -R opendkim:opendkim /etc/dkimkeys
chmod 700 "$key"

cat > /etc/opendkim.conf <<EOF
Mode                s
Domain              $MAIL_DOMAIN
Selector            $selector
KeyFile             $key/$selector.private
Canonicalization    relaxed/simple
# So that nobody can add a second sender or subject to a signed message.
OversignHeaders     From,Subject,Date,To
InternalHosts       0.0.0.0/0,::/0
Socket              inet:8891@127.0.0.1
UserID              opendkim
Syslog              no
EOF

# Only the containers of this network may send, and only from this domain.
postconf -X mynetworks  # written by the package
postconf \
    "myhostname = $host" \
    'mydestination =' \
    'mynetworks_style = subnet' \
    'smtpd_relay_restrictions = permit_mynetworks, reject' \
    'smtpd_recipient_restrictions = permit_mynetworks, reject' \
    "smtpd_sender_restrictions = check_sender_access inline:{{$MAIL_DOMAIN = OK}}, reject" \
    'local_transport = error:no mailbox here' \
    'inet_interfaces = all' \
    'inet_protocols = ipv4' \
    'smtp_tls_security_level = may' \
    'smtp_tls_CApath = /etc/ssl/certs' \
    'smtpd_milters = inet:127.0.0.1:8891' \
    'non_smtpd_milters = inet:127.0.0.1:8891' \
    'milter_default_action = tempfail' \
    'message_size_limit = 1048576' \
    'maximal_queue_lifetime = 1h' \
    'bounce_queue_lifetime = 0' \
    'notify_classes =' \
    'maillog_file = /dev/stdout'
# The files that the chroot would need are not prepared outside of a normal system.
postconf -F '*/*/chroot = n'

echo "To publish in the DNS of $MAIL_DOMAIN, where <address> is the public one of this server:"
echo "  $host.  A    <address>"
echo "  $MAIL_DOMAIN.  TXT  \"v=spf1 ip4:<address> -all\"     (add ip4:… to the one you may have)"
echo "  _dmarc.$MAIL_DOMAIN.  TXT  \"v=DMARC1; p=none\""
sed 's/^/  /' "$key/$selector.txt"
echo "The reverse DNS of <address>, set by its host, must be $host."

opendkim -f &
dkim=$!
postfix start-fg &
postfix=$!
trap 'kill $dkim $postfix 2>/dev/null' TERM INT
# If one of them stops, stop the container: Docker starts it again.
while kill -0 $dkim 2>/dev/null && kill -0 $postfix 2>/dev/null; do
    sleep 5 &
    wait $! || true
done
kill $dkim $postfix 2>/dev/null || true
wait
