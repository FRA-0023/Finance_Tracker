"""
Eccezioni di dominio per il sistema contabile e finanziario.
Isolate all'interno del Core, indipendenti da SQLite o librerie esterne.
"""


class FinanceTrackerDomainError(Exception):
    """Eccezione base per il dominio Finance Tracker."""
    pass


class InvalidAmountError(FinanceTrackerDomainError):
    """Sollevata quando l'importo viola il vincolo di essere non nullo."""
    pass


class RelationalConstraintError(FinanceTrackerDomainError):
    """Sollevata in presenza di violazioni tra tipologia, categoria e controparte."""
    pass


class AccountNotFoundError(FinanceTrackerDomainError):
    """Sollevata quando il conto richiesto non è presente nel sistema."""
    pass


class TransactionNotFoundError(FinanceTrackerDomainError):
    """Sollevata quando la transazione richiesta per modifica o consultazione non esiste."""
    pass


class AuthenticationFailedError(FinanceTrackerDomainError):
    """Sollevata quando la passphrase di accesso o decifratura non è valida."""
    pass


class DuplicateTransactionError(FinanceTrackerDomainError):
    """Sollevata quando una transazione risulta già registrata nel sistema."""
    pass


class DuplicateOperationError(FinanceTrackerDomainError):
    """Sollevata quando un'operazione di investimento risulta già registrata."""
    pass


class ValidationError(FinanceTrackerDomainError):
    """Sollevata quando uno o più parametri contabili violano i criteri di validità o coerenza."""
    pass
