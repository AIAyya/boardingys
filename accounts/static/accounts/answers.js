// Spaces around the normalized phrase delimit Russian words (JS \b is ASCII-based).
function normalize(text) {
  return ' ' + text.toLowerCase().replaceAll('ё', 'е').replace(/[^а-яa-z0-9]+/g, ' ').trim() + ' ';
}

const aliases = {
  experience: {
    1: / (?:новичок|только пробую|только начинаю|впервые|первый день|первый раз) /,
    2: / (?:несколько|пару|пара|два|три|четыре|[2-4]) (?:дня|дней|раз|раза) /,
    3: / (?:первый|второй|один|два|[12](?: й)?) сезон(?:а)? /,
    4: / (?:несколько сезонов|третий сезон|четвертый сезон|(?:три|четыре|[34]) сезона) /,
    5: / много (?:сезонов|лет) /,
  },
  technique: {
    1: / (?:учусь тормозить|учусь менять кант|учусь перекантовываться) /,
    2: / (?:связываю повороты|связанные повороты) на пологом /,
    3: / (?:управляю скоростью|контролирую скорость|регулирую скорость) /,
    4: / меняю (?:ритм|технику) /,
    5: / (?:держу|сохраняю) (?:выбранную )?траекторию на меняющемся рельефе /,
  },
  terrain: {
    1: / (?:учебном|учебный склон|учебке|нигде) /,
    2: / (?:простых|легких|простые трассы|легкие трассы) /,
    3: / (?:средней сложности|средних|средние трассы) /,
    4: / (?:крутых|крутые трассы) /,
    5: / (?:сложном рельефе|сложный рельеф|неоднородном покрытии) /,
  },
  skills: {
    'edge-stop': / (?:останавливаюсь|остановка|торможу|тормозить) на (?:двух|2|обоих) кантах /,
    'first-turns': / связываю повороты на пологом /,
    'reading-terrain': / читаю рельеф /,
    'flat-balance': / (?:баланс|равновесие) на плоской доске /,
    'linked-turns': / контролирую скорость в дугах /,
    'switch-turns': / повороты в свитче /,
    'small-jump': / прыгаю с (?:малого|маленького) трамплина /,
    ollie: / (?:олли|ollie) /,
  },
};

// Only offer values actually rendered by the server for this question.
function matches(field, phrase, choices) {
  return choices.filter(({ label, value }) =>
    phrase.includes(normalize(label)) || aliases[field][value]?.test(phrase)
  ).map(choice => choice.value);
}

const negative = / (?:не|нет|ни|без|кроме) /;

function matchSkills(text, choices) {
  const selected = new Set();
  const excluded = new Set();
  for (const part of text.toLowerCase().split(/[,;.!?]+|\s(?:но|а|зато)\s/)) {
    const phrase = normalize(part);
    const values = matches('skills', phrase, choices);
    const negated = negative.test(phrase);
    // A negation spanning several skills or standing alone needs clarification.
    if (negated && values.length !== 1) return [];
    for (const value of values) (negated ? excluded : selected).add(value);
  }
  if ([...selected].some(value => excluded.has(value))) return [];
  return [...selected];
}

export function matchAnswer(field, text, choices) {
  let phrase = normalize(text);
  const exact = choices.filter(choice => normalize(choice.label) === phrase);
  if (exact.length) return exact.length === 1 ? [exact[0].value] : [];
  if (field === 'experience') {
    // Both expressions describe a single option despite the negation or conjunction.
    phrase = phrase.replace(/ (?:(?:ни разу )?не катал(?:ся|ась)|опыта нет|нет опыта) /, ' новичок ')
      .replace(' один или два сезона ', ' два сезона ');
  }
  if (/ (?:хочу|планирую|научиться|или) /.test(phrase)) return [];
  if (field === 'skills') {
    return phrase.includes(' учусь ') ? [] : matchSkills(text, choices);
  }
  if (negative.test(phrase)) return [];
  const values = matches(field, phrase, choices);
  return values.length === 1 ? values : [];
}
