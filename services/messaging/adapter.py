import logging
import uuid
import time
from typing import Optional

logger = logging.getLogger("otdzen.messaging")

class EmailAdapter:
    def __init__(self):
        self.provider = "mock_sendgrid"

    async def send_outbound(self, to_address: str, subject: str, body: str, conversation_id: int) -> str:
        """
        Send an email and track it back to the conversation.
        """
        message_id = f"msg_{uuid.uuid4().hex[:8]}"
        logger.info(f"Sending email to {to_address} (Conv: {conversation_id}) -> Thread: {message_id}")
        logger.debug(f"Subject: {subject}")
        # Append disclosure required by constraints
        body_with_disclosure = body + "\n\n---\nDelivered by OTDZEN AI Buyer Agent."
        
        return message_id

    async def poll_inbound(self):
        """
        Stub for checking the mailbox for replies.
        In reality, we would use webhooks or IMAP idle.
        """
        pass

email_adapter = EmailAdapter()
