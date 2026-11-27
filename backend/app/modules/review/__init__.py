"""Review tasks and scheme review decisions.

Scheme review is implemented here: an authorised reviewer approves or overturns a
scheme's registry record, and every decision is persisted with reviewer identity,
timestamp and reason, with history preserved in the audit chain.
"""
