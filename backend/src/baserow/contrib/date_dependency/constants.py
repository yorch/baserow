LINKROW_ROLE_PREDECESSORS = "predecessors"
LINKROW_ROLE_SUCCESSORS = "successors"
LINKROW_ROLE_CHOICES = [
    (LINKROW_ROLE_PREDECESSORS, "Predecessors"),
    (LINKROW_ROLE_SUCCESSORS, "Successors"),
]

# Only the end-to-start connection type is implemented. The other values exist in
# the model for compatibility with data created by the original implementation, but
# they are never exposed and are treated like end-to-start by the calculators.
CONNECTION_END_TO_START = "end-to-start"
CONNECTION_END_TO_END = "end-to-end"
CONNECTION_START_TO_END = "start-to-end"
CONNECTION_START_TO_START = "start-to-start"
CONNECTION_TYPE_CHOICES = [
    (CONNECTION_END_TO_START, "End to start"),
    (CONNECTION_END_TO_END, "End to end"),
    (CONNECTION_START_TO_END, "Start to end"),
    (CONNECTION_START_TO_START, "Start to start"),
]

BUFFER_TYPE_FLEXIBLE = "flexible"
BUFFER_TYPE_FIXED = "fixed"
BUFFER_TYPE_NONE = "none"
BUFFER_TYPE_CHOICES = [
    (BUFFER_TYPE_FLEXIBLE, "Flexible"),
    (BUFFER_TYPE_FIXED, "Fixed"),
    (BUFFER_TYPE_NONE, "None"),
]

DATE_DEPENDENCY_RULE_TYPE = "date_dependency"
RECALCULATE_QUEUE = "export"

DURATION_FORMAT = "d h"
