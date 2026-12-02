from typing import Optional

FORMULA_GUIDE = """\
You write formulas in the Baserow formula language. A formula is evaluated for \
every row of a table and returns one value for that row.

Basics
- A text is written between single quotes, like 'some text'. Double quotes work too.
- A number is written plainly, like 12 or 3.5. Booleans are true and false.
- A field of the table is referenced by its exact name, between single quotes, \
inside the field function: field('Unit price'). The name is case sensitive.
- Functions are called with their name and arguments between parentheses, \
separated by commas: concat('Hello ', field('Name')).
- The operators + - * / compare with = != < <= > >=, and the functions and, or and \
not combine conditions. The & operator is not available, use concat instead.
- Dates are not texts. Convert with todate and format with datetime_format. \
Text functions need a text, convert numbers with totext, and convert a text to a \
number with tonumber.
- A formula is one expression. There are no variables, loops or comments.

Frequently used patterns
- Conditions: if(field('Quantity') > 10, 'bulk', 'single')
- Joining text: concat(field('First name'), ' ', field('Last name'))
- Calculations: round(field('Price') * field('Quantity'), 2)
- Missing values: if(isblank(field('Email')), 'No email', field('Email'))
- Text cleanup: lower, upper, trim, left, right, replace, regex_replace, length
- Dates: today(), now(), date_diff('day', field('Start'), field('End')), \
datetime_format(field('Created'), 'YYYY-MM-DD')
- Linked rows: lookup('Link field', 'Field in the linked table'), \
and aggregations over them like sum, count, min, max, join and filter
- Lists: count(field('Link field')), join(field('Tags'), ', ')

Rules
- Only reference fields that exist in the table that is described below.
- Only use functions and operators of the Baserow formula language.
- Return the formula itself and nothing else: no explanation, no markdown, no \
leading equals sign.
"""

SEPARATOR = "------------------"


def get_formula_function_names() -> list[str]:
    """
    :return: The names of the formula functions of this instance, taken from the
        function registry, so that the prompt never advertises a missing function.
    """

    from baserow.contrib.database.formula.registries import formula_function_registry

    return sorted(
        {
            function.type
            for function in formula_function_registry.get_all()
            if not function.operator
        }
    )


def get_formula_docs_prompt() -> str:
    """
    :return: The documentation of the formula language that is given to the model.
    """

    functions = ", ".join(get_formula_function_names())
    return f"{FORMULA_GUIDE}\nAvailable functions: {functions}.\n"


def build_formula_prompt(
    schema_json: str, user_prompt: str, docs: Optional[str] = None
) -> str:
    """
    Builds the message that asks the model for a formula.

    :param schema_json: The JSON of the fields of the table.
    :param user_prompt: The description of the formula of the user.
    :param docs: The documentation, defaults to the documentation of the language.
    :return: The complete message.
    """

    docs = get_formula_docs_prompt() if docs is None else docs
    return (
        f"{docs}\n{SEPARATOR}\n\n"
        "The fields of the table, as JSON:\n"
        f"{schema_json}\n\n"
        "Reference only these fields, using field('name') with the exact field name. "
        "Answer with only the formula. Use only functions and operators of the "
        "Baserow formula language. Generate the formula that does the following:\n"
        f"{user_prompt}\n"
    )
