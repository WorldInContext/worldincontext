#!/bin/sh
# Send one signed message, to check the delivery and the DNS: send-test me@example.org
set -eu
to=${1:?usage: send-test <your address>}
/usr/sbin/sendmail -f "test@$MAIL_DOMAIN" -- "$to" <<EOF
From: WorldInContext <test@$MAIL_DOMAIN>
To: $to
Subject: Test of the mail server
Date: $(date -R)
Message-ID: <$(date +%s).$$@$MAIL_DOMAIN>

This message comes from the mail server of WorldInContext.
EOF
echo "Queued. The result is in: docker compose logs mail"
