class TicketError(Exception):
    """Uma regra de chamados foi violada. A mensagem pode ser mostrada ao usuário."""


class InvalidTransitionError(TicketError):
    """A ação não cabe na situação atual do chamado."""
