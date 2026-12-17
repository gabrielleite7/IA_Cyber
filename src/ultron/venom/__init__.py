"""VENOM — cybersecurity mentorship layer on top of the Ultron/OpenJarvis base.

This subpackage adds everything that makes VENOM a Kali-focused cybersecurity
mentor and that the base framework does not provide:

- ``venom.kali``     : PTY terminal observation + a permission-aware execution broker
- ``venom.kali.tools``: a knowledge base of offensive/defensive tools (nmap, burp, ...)
- ``venom.agents``   : specialized security agents (pentest, red/blue team, linux, ...)
- ``venom.reports``  : professional Markdown report generation

Design rule: this package depends only on the Python standard library so it can
be imported and unit-tested without the full ML/voice stack. Integration with
the base framework (engines, speech, server) happens through thin adapters, not
hard imports.

Engineering language: English. End-user language: Brazilian Portuguese (pt-BR).
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
