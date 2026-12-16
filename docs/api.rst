API reference
=============

Client
------

.. autoclass:: dst.DSTClient
   :members:
   :undoc-members:
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url, default_timeout,
      rate_limit, retry_policy, logger, error_class, default_cache_ttl

.. autodata:: dst.CELL_LIMIT

.. autodata:: dst.RATE_LIMIT
   :no-value:

Time codes
----------

.. autofunction:: dst.period_start

Data objects
------------

.. autoclass:: dst.Subject
   :members:

.. autoclass:: dst.TableSummary
   :members:

.. autoclass:: dst.TableInfo
   :members:

.. autoclass:: dst.Variable
   :members:

.. autoclass:: dst.Value
   :members:

Exceptions
----------

.. autoexception:: dst.DSTError
   :show-inheritance:

.. autoexception:: dst.DSTHTTPError
   :show-inheritance:

.. autoexception:: dst.NotFoundError
   :show-inheritance:

.. autoexception:: dst.CellLimitError
   :show-inheritance:

.. autoexception:: dst.BlockedError
   :show-inheritance:

Command line
------------

.. autofunction:: dst.cli.main

.. autofunction:: dst.cli.cli
