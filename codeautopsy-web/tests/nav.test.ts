import assert from 'node:assert/strict';
import { test } from 'node:test';
import { placeOf } from '../src/architecture/place.ts';
import { isGitHub, repositoryUrl } from '../src/components/product/nav.ts';

test('every accepted form of an address becomes one', () => {
  for (const a of ['pallets/flask', 'github.com/pallets/flask', 'https://www.github.com/pallets/flask/', 'git@github.com:pallets/flask.git', ' https://github.com/pallets/flask.git '])
    assert.equal(repositoryUrl(a), 'https://github.com/pallets/flask', a);
  assert.equal(repositoryUrl('https://github.com/pallets/flask/tree/feature/x'), 'https://github.com/pallets/flask/tree/feature/x');
});

test('anything else is refused', () => {
  for (const a of ['', 'flask', 'https://gitlab.com/a/b', 'https://github.com.evil.org/a/b', 'javascript:alert(1)', 'a/..', '-a/b', 'a/b c'])
    assert.equal(repositoryUrl(a), null, a);
  assert.deepEqual([isGitHub('https://github.com/a/b'), isGitHub('https://github.community/a'), isGitHub(null)], [true, false, false]);
});

test('a place is written with the lines it has', () => {
  const at = (start_line: number | null, end_line: number | null) => placeOf({ file: 'a.py', start_line, end_line, url: null });
  assert.deepEqual([at(null, null), at(3, null), at(3, 3), at(3, 9)], ['a.py', 'a.py:3', 'a.py:3', 'a.py:3-9']);
});
