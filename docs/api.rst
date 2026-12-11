API reference
=============

Client
------

.. autoclass:: dst.DSTClient
   :members:
   :undoc-members:
   :show-inheritance:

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

.. autofunction:: dst.__main__.main

.. autofunction:: dst.__main__.cli
