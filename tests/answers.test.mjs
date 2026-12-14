import assert from 'node:assert/strict';
import test from 'node:test';
import { matchAnswer } from '../accounts/static/accounts/answers.js';

const ratings = ['1', '2', '3', '4', '5'].map(value => ({ value, label: `Вариант ${value}` }));
const skills = [
  { value: 'edge-stop', label: 'Остановка на двух кантах' },
  { value: 'flat-balance', label: 'Баланс на плоской доске' },
  { value: 'ollie', label: 'Олли на ровном склоне' },
  { value: 'short-turns', label: 'Короткие повороты' },
];

test('Подписи формы нормализуются и имеют приоритет над словарём', () => {
  const choices = [{ value: 'new', label: 'Ещё не катался или только пробую' }];
  assert.deepEqual(matchAnswer('experience', '  ЕЩЕ не катался, или только пробую! ', choices), ['new']);
  assert.deepEqual(matchAnswer('experience', 'Катаюсь второй сезон', choices), []);
  assert.deepEqual(matchAnswer('skills', 'Олли', skills.slice(0, 2)), []);
});

test('Разговорный ответ даёт только оценку текущего вопроса', () => {
  const cases = {
    experience: ['Я пока новичок', 'Пару дней на склоне', 'Катаюсь второй сезон',
      'Регулярно катаюсь несколько сезонов', 'Уже много сезонов'],
    technique: ['Учусь тормозить', 'Связываю повороты на пологом', 'Контролирую скорость и длину поворотов',
      'Меняю ритм и технику', 'Держу траекторию на меняющемся рельефе'],
    terrain: ['На учебном склоне', 'На простых подготовленных', 'Трассы средней сложности',
      'На знакомых крутых трассах', 'На сложном рельефе'],
  };
  for (const [field, phrases] of Object.entries(cases)) {
    phrases.forEach((text, i) => assert.deepEqual(matchAnswer(field, text, ratings), [String(i + 1)], text));
  }
  assert.deepEqual(matchAnswer('experience', 'Катаюсь 2 сезона по простым трассам', ratings), ['3']);
  assert.deepEqual(matchAnswer('experience', 'Ещё ни разу не каталась', ratings), ['1']);
  assert.deepEqual(matchAnswer('experience', 'Один или два сезона', ratings), ['3']);
  assert.deepEqual(matchAnswer('terrain', 'На средних', ratings), ['3']);
  assert.deepEqual(matchAnswer('terrain', 'Катаюсь второй сезон', ratings), []);
});

test('Неясные, противоречивые и отрицаемые ответы требуют уточнения', () => {
  for (const [field, text] of [
    ['experience', 'Давно, но редко'], ['experience', 'Второй сезон или несколько дней'],
    ['experience', '12 сезонов'], ['technique', 'Не умею связывать повороты на пологом'],
    ['terrain', 'На трассах'], ['terrain', 'Не на простых подготовленных'],
    ['terrain', 'На учебном склоне и на крутых трассах'], ['terrain', 'На простых или не знаю'],
    ['terrain', 'На простых или сложных трассах'], ['terrain', ''],
  ]) assert.deepEqual(matchAnswer(field, text, ratings), [], text);
});

test('Список навыков поддерживает несколько отметок, повторы и отрицания', () => {
  const text = 'Останавливаюсь на обоих кантах, держу баланс на плоской доске, олли пока не умею';
  assert.deepEqual(matchAnswer('skills', text, skills), ['edge-stop', 'flat-balance']);
  assert.deepEqual(matchAnswer('skills', 'Олли, олли и короткие повороты', skills), ['ollie', 'short-turns']);
  assert.deepEqual(matchAnswer('skills', 'Не умею олли', skills), []);
  assert.deepEqual(matchAnswer('skills', 'Олли и короткие повороты не умею', skills), []);
  assert.deepEqual(matchAnswer('skills', 'Олли умею, но олли не получается', skills), []);
  assert.deepEqual(matchAnswer('skills', 'Олли пока нет, но умею короткие повороты', skills), ['short-turns']);
  assert.deepEqual(matchAnswer('skills', 'Хочу научиться олли', skills), []);
  assert.deepEqual(matchAnswer('skills', 'Роллинг', skills), []);
});
