-- Searches: word, country, day, number of times, number of times without a result
CREATE TABLE IF NOT EXISTS recherches (
  terme TEXT NOT NULL, pays TEXT NOT NULL, jour TEXT NOT NULL,
  fois INTEGER NOT NULL DEFAULT 0, sans_resultat INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (terme, pays, jour)
) WITHOUT ROWID;
-- Copies of codes: id of the code, day, number
CREATE TABLE IF NOT EXISTS copies (
  code TEXT NOT NULL, jour TEXT NOT NULL, fois INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (code, jour)
) WITHOUT ROWID;
-- "Does this code work?": number of yes and no per day
CREATE TABLE IF NOT EXISTS votes (
  code TEXT NOT NULL, jour TEXT NOT NULL,
  oui INTEGER NOT NULL DEFAULT 0, non INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (code, jour)
) WITHOUT ROWID;
