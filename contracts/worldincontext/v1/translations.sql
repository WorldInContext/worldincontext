-- What to show in a language instead of the French texts that the other queries give: names,
-- definitions, notes. A text that is not here is shown in French.
SELECT text, translation
FROM wording_translation
WHERE language = $1
