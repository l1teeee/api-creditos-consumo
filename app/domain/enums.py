from enum import StrEnum


class DocumentType(StrEnum):
    CC = "CC"
    CE = "CE"
    NIT = "NIT"
    PASAPORTE = "PASAPORTE"


class RiskCategory(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"


class RateType(StrEnum):
    EA = "EA"
    NMV = "NMV"


class AmortizationType(StrEnum):
    CUOTA_FIJA = "CUOTA_FIJA"
    ABONO_CONSTANTE = "ABONO_CONSTANTE"


class LoanStatus(StrEnum):
    RADICADO = "RADICADO"
    APROBADO = "APROBADO"
    DESEMBOLSADO = "DESEMBOLSADO"
    AL_DIA = "AL_DIA"
    EN_MORA = "EN_MORA"
    REESTRUCTURADO = "REESTRUCTURADO"
    CASTIGADO = "CASTIGADO"
    PAGADO = "PAGADO"


class InstallmentStatus(StrEnum):
    PENDIENTE = "PENDIENTE"
    PARCIAL = "PARCIAL"
    PAGADA = "PAGADA"


class PaymentMethod(StrEnum):
    PSE = "PSE"
    CONSIGNACION = "CONSIGNACION"
    DEBITO_AUTOMATICO = "DEBITO_AUTOMATICO"
    CORRESPONSAL = "CORRESPONSAL"


class PaymentStatus(StrEnum):
    APLICADO = "APLICADO"
    ANULADO = "ANULADO"


class Concept(StrEnum):
    COSTAS = "COSTAS"
    SEGURO = "SEGURO"
    OTROS = "OTROS"
    MORA = "MORA"
    CORRIENTE = "CORRIENTE"
    CAPITAL = "CAPITAL"
    ABONO_CAPITAL = "ABONO_CAPITAL"


class AccrualKind(StrEnum):
    CORRIENTE = "CORRIENTE"
    CORRIENTE_ANTICIPADA = "CORRIENTE_ANTICIPADA"
    MORA = "MORA"


class AccountNature(StrEnum):
    DEBITO = "DEBITO"
    CREDITO = "CREDITO"


class EntryType(StrEnum):
    DESEMBOLSO = "DESEMBOLSO"
    CAUSACION = "CAUSACION"
    RECAUDO = "RECAUDO"
    COSTAS = "COSTAS"
    REVERSO = "REVERSO"
