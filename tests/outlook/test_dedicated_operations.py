"""Exercise the Outlook MCP operations through an intercepted Chromium session."""

import asyncio
from contextlib import asynccontextmanager
from html import escape
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, PropertyMock, patch
from urllib.parse import urlsplit

from mcp import Client

from all_abt_ntu.server import create_server
from all_abt_ntu.services.outlook import client as outlook_client
from all_abt_ntu.services.outlook.browser import workspace as outlook_workspace
from all_abt_ntu.services.outlook.browser.mail.inbox import row_state
from all_abt_ntu.services.outlook.browser.mail.messages import open_conversation
from all_abt_ntu.services.outlook.browser.session import (
    OutlookBrowser,
    OutlookError,
    OutlookSession,
)
from all_abt_ntu.shared.browser import chromium_installed


SEARCH = """
<button>New mail</button>
<div role="treeitem" aria-label="Inbox folder, 17 unread messages" aria-selected="true">Inbox</div>
<div role="search">
  <button id="searchScopeButtonId" hidden onclick="scopeMenu.hidden = false">Archive</button>
  <input role="combobox" aria-label="Search for email" aria-expanded="false">
  <button id="submit-search" hidden onclick="submitQuery()">Search</button>
</div>
<div id="scope-menu" role="menu" hidden>
  <div role="menuitemradio" onclick="setScope('All folders')">All folders</div>
  <div role="menuitemradio" onclick="setScope('Current folder')">Current folder</div>
</div>
<button id="exit" hidden onclick="showInbox()">Exit search</button>
<div id="read-menu" role="menu" hidden>
  <button role="menuitem" onclick="changeReadState()"></button>
</div>
<main id="view"></main>
<div id="reader"></div>
<script>
const view = document.querySelector('#view');
const searchBox = document.querySelector('input');
const searchButton = document.querySelector('#submit-search');
const exit = document.querySelector('#exit');
const menu = document.querySelector('#read-menu');
const scopeMenu = document.querySelector('#scope-menu');
const scopeButton = document.querySelector('#searchScopeButtonId');
// Outlook searches only the open folder unless the Inbox is open.
function setScope(name) {
  scopeButton.innerText = name === 'Current folder' ? 'Inbox' : name;
  scopeMenu.hidden = true;
}
const read = new Set();
let target;
let mount;
let firstSubmit = true;
let pending;
// Clicks on the box that Outlook answers by giving the focus back to the list.
let shy = 0;
// Searches that Outlook runs in the folder that was open, whatever was chosen.
let stubborn = 0;
// Outlook shows where it searches while the box is in use and beside the results.
searchBox.addEventListener('click', () => {
  if (shy-- > 0) return searchBox.blur();
  scopeButton.hidden = false;
});
function markLabel(id) {
  return read.has(id) ? 'Mark as unread' : 'Mark as read';
}
function openReadMenu(event, id) {
  event.preventDefault();
  target = id;
  menu.firstElementChild.innerText = markLabel(id);
  menu.hidden = false;
}
function changeReadState() {
  if (read.has(target)) read.delete(target);
  else read.add(target);
  menu.hidden = true;
  mount();
}
function openResult(id) {
  history.replaceState(null, "", "/mail/0/search/id/result-" + id);
  setTimeout(() => {
    document.querySelector("#reader").innerHTML =
      '<section aria-label="Email message"><span role="button" aria-label="From: Example Sender"></span>' +
      '<div aria-label="Message body">Body ' +
      id + '</div></section>';
  }, 60);
}
function showInbox() {
  // Leaving a search drops the results it was still waiting for.
  clearTimeout(pending);
  exit.hidden = true;
  scopeButton.hidden = true;
  view.innerHTML = '<div role="listbox" aria-label="Message list">' +
    '<div role="option" data-convid="old-inbox-row">Old inbox row</div></div>';
}
function showResults() {
  view.innerHTML = '<div role="listbox" aria-label="Message list">' +
    '<div data-testid="virtuoso-scroller" style="height:200px;overflow-y:auto">' +
    '<div style="position:relative;height:650px"></div></div></div>';
  const scroller = view.querySelector('[data-testid="virtuoso-scroller"]');
  const content = scroller.firstElementChild;
  // A folder without a match gets the matches of every folder, under a notice.
  const elsewhere = scopeButton.innerText !== 'All folders' && searchBox.value.includes('elsewhere');
  const ids = scopeButton.innerText === 'All folders' || elsewhere ? [0, 1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] :
    scopeButton.innerText === 'Inbox' ? [0, 1, 2] : [];
  if (elsewhere) view.insertAdjacentHTML('afterbegin', '<div><span>Showing results from all folders. ' +
    'Nothing found in </span><b>' + scopeButton.innerText + '</b><span>.</span></div>');
  mount = () => {
    const offset = Math.floor(scroller.scrollTop / 50);
    content.innerHTML = ids.slice(offset, offset + 4).map((id, index) =>
      id === 10 && read.has(id) && searchBox.value === 'isread:no' ? '' :
      '<div role="option" aria-setsize="0" oncontextmenu="openReadMenu(event,' + id +
      ')" onclick="openResult(' + id + ')" data-convid="result-' + id +
      '" aria-label="Collapsed search result ' + id +
      '" style="position:absolute; height:50px;top:' + ((offset + index) * 50) + 'px">Result ' + id +
      '<button title="' + markLabel(id) + '">Toggle</button>' +
      '<button aria-label="' + markLabel(id) + '">Toggle</button></div>'
    ).join('');
  };
  scroller.addEventListener('scroll', () => setTimeout(mount, 60));
  mount();
}
function submitQuery() {
  const query = searchBox.value;
  exit.hidden = false;
  scopeButton.hidden = false;
  if (stubborn-- > 0) scopeButton.innerText = 'Archive';
  pending = setTimeout(() => {
    if (query.includes('folder:')) view.innerHTML = "<p>We didn't find anything</p>";
    else showResults();
  }, 250);
}
searchBox.addEventListener('input', () => { searchButton.hidden = searchBox.value !== 'isread:yes'; });
searchBox.addEventListener('keydown', event => {
  if (event.key !== 'Enter' || !searchButton.hidden) return;
  if (firstSubmit) { firstSubmit = false; return; }
  submitQuery();
});
showInbox();
</script>
"""


# The mail view as Outlook builds it: rows with no test hooks whose label repeats the
# displayed lines, a virtualised list loaded a page at a time, and a reading pane that
# states how many messages it holds before it has rendered them.
MAILBOX = r"""
<button>New mail</button>
<div id="tree"></div>
<div id="view" data-app-section="MessageList"></div>
<div id="filter-menu"></div>
<button onclick="moveMenu()">Move to</button>
<div id="notice" role="status"></div>
<div id="reader"></div>
<script>
// Outlook keeps the mailbox's settings, with its time zone, in the page's storage.
localStorage.setItem('olk-sdmp', JSON.stringify({owaUserConfig: {UserOptions: {
  TimeZoneStr: 'Singapore Standard Time'}}}));
const pad = ' \u034f \u200c \u034f \u200c';
const mail = (id, extra) => Object.assign({id, who: 'Sender ' + id.slice(-2),
  email: 's' + id.slice(-2) + '@example.invalid', subject: 'Subject ' + id, shown: '9:42 PM',
  stamp: 'Mon 12/7/2026 9:42 PM', preview: 'Preview of ' + id, messages: 1}, extra);
const boxes = {
  inbox: {title: 'Inbox - 45 items (1 unread)', rows: [
    mail('inbox-0000', {pinned: true, shown: 'Fri 12/04', flagged: true}),
    mail('inbox-0001', {pinned: true, shown: '9/22/2026', messages: 3}),
    ...Array.from({length: 30}, (_, n) => mail('inbox-' + String(n + 2).padStart(4, '0'),
      n === 0 ? {unread: true, attachments: true} : n === 1 ? {messages: 3, reply: 2} :
      n === 2 ? {messages: 2, stated: 3} : {}))]},
  sentitems: {title: 'Sent Items - 2 items (0 unread)', rows: [
    mail('sent-0001', {email: null, who: 'Dr Recipient; Ms Other', messages: 2}),
    mail('sent-0002', {email: null, who: 'Dr Recipient', messages: 4, folded: [1, 2, 3]})]},
  projects: {title: 'Projects - 0 items', rows: []},
  deleteditems: {title: 'Deleted Items - 3 items (1 unread)', rows: [
    mail('deleted-0001', {pictures: [1], files: [1]}), mail('deleted-0002', {messages: 3, stuck: true}),
    mail('deleted-0003', {messages: 3, folded: [1, 2], jammed: true}),
    mail('deleted-0004', {messages: 2, empty: [2], when: 'Thu 3/12/2026 5:30 PM'}),
    mail('deleted-0005', {messages: 3, files: [1, 3], folded: [1]})]},
  oldprojects: {title: 'Projects', level: 3, rows: [mail('removed-0001')]},
  archive: {title: 'Archive - 5 items (0 unread)', rows: [
    mail('archive-0001', {messages: 6}), mail('archive-0002', {rich: true})]},
  // Outlook opens a draft for editing, and keeps the row of one it has open chosen.
  drafts: {title: 'Drafts - 3 items', rows: [
    mail('draft-0001', {draft: true, email: null, who: 'Dr Recipient'}),
    mail('draft-0002', {draft: true, email: null, who: '', subject: '(No subject)'}),
    mail('draft-0003', {draft: true, email: null, who: 'Ms Other', inert: true})]},
  // Junk Email is not grouped into conversations: a row opens one message, under that message's id.
  junkemail: {title: 'Junk Email - 3 items (1 unread)', rows: [
    mail('junk-0001', {single: true, rich: true}), mail('junk-0002', {single: true}),
    mail('junk-0003', {single: true, files: [1], unread: true, atOnce: true})]},
};
// The Inbox is split in two tabs. A filter applies to the tab on screen.
boxes.inbox.other = [mail('other-0001', {unread: true, atOnce: true}), mail('other-0002'),
  mail('other-0003', {unread: true})];
const filters = {all: 'All', unread: 'Unread', flagged: 'Flagged', has_files: 'Has files'};
const tree = document.querySelector('#tree');
const view = document.querySelector('#view');
const reader = document.querySelector('#reader');
const filterMenu = document.querySelector('#filter-menu');
const reloaded = performance.getEntriesByType('navigation')[0]?.type === 'reload';
let current = 'inbox';
let tab = 'focused';
let filter = 'all';
let selected = null;
let loaded = 0;
let loading = false;
const source = () => current === 'inbox' && tab === 'other' ? boxes.inbox.other : boxes[current].rows;
const matches = row => filter === 'all' || (filter === 'unread' && row.unread) ||
  (filter === 'flagged' && row.flagged) || (filter === 'has_files' && row.attachments);
const ordered = () => [...source().filter(matches).filter(row => row.pinned),
  ...source().filter(matches).filter(row => !row.pinned)];
const find = id => Object.values(boxes).flatMap(box => [...box.rows, ...(box.other || [])]).find(row => row.id === id);

function showTree() {
  tree.innerHTML = '<div role="treeitem" aria-level="1">Favorites</div>' +
    '<div role="treeitem" aria-level="1">student@example.invalid</div>' +
    Object.entries(boxes).map(([key, box]) => '<div role="treeitem" aria-level="' + (box.level || 2) +
      '" aria-selected="' + (key === current) + '" title="' + box.title + '" onclick="openFolder(\'' + key +
      '\')">' + box.title.split(' - ')[0] + (key === 'inbox' ? ' <span>1</span>' : '') + '</div>').join('');
}
function openFolder(key) {
  current = key;
  tab = 'focused';
  filter = 'all';
  showTree();
  history.replaceState(null, '', '/mail/0/' + key + '/');
  closeReader();
  setTimeout(showList, 80);
}
function openTab(name) {
  tab = name;
  filter = 'all';
  setTimeout(showList, 80);
}
// The filter's button names the filter in use and then turns it off.
function filterButton() {
  if (filter !== 'all') return setFilter('all');
  filterMenu.innerHTML = '<div role="menu">' + Object.entries(filters).map(([key, name]) =>
    '<div role="menuitemradio" aria-checked="' + (key === filter) + '" onclick="setFilter(\'' + key +
    '\')"><i aria-hidden="true">#</i> ' + name + '</div>').join('') + '</div>';
}
function setFilter(name) {
  filterMenu.innerHTML = '';
  setTimeout(() => { filter = name; showList(); }, 150);
}
function showList() {
  loaded = Math.min(ordered().length, 10);
  const tabs = current !== 'inbox' ? '' : ['focused', 'other'].map(name => '<button role="tab" aria-selected="' +
    (name === tab) + '" onclick="openTab(\'' + name + '\')">' + name[0].toUpperCase() + name.slice(1) + '</button>').join('');
  const header = '<div>' + tabs + '<button aria-haspopup="menu" aria-label="' +
    (filter === 'all' ? 'Filter' : filters[filter]) + '" onclick="filterButton()"></button>' +
    '<button aria-haspopup="menu" aria-label="Sorted: By Date"></button></div>';
  if (!loaded) {
    view.innerHTML = header + (filter === 'all' ? '<span>Nothing in folder</span>' :
      '<span>No ' + filters[filter].toLowerCase() + ' messages</span>' +
      '<button onclick="setFilter(\'all\')">Clear filter</button>');
    return;
  }
  view.innerHTML = header + '<div role="listbox" aria-label="Message list">' +
    '<div data-testid="virtuoso-scroller" style="height:400px;overflow-y:auto">' +
    '<div style="position:relative"></div></div></div>';
  view.querySelector('[data-testid="virtuoso-scroller"]').addEventListener('scroll', () => setTimeout(mount, 30));
  mount();
}
function mount() {
  const scroller = view.querySelector('[data-testid="virtuoso-scroller"]');
  if (!scroller) return;
  const rows = ordered().slice(0, loaded);
  scroller.firstElementChild.style.height = rows.length * 100 + 'px';
  const first = Math.floor(scroller.scrollTop / 100);
  scroller.firstElementChild.innerHTML = rows.slice(first, first + 6)
    .map((item, index) => rowHtml(item, first + index)).join('');
  // The mark of a draft is drawn a moment after its row.
  setTimeout(() => view.querySelectorAll('[data-mark]').forEach(mark => { mark.hidden = false; }), 300);
  if (scroller.scrollTop + scroller.clientHeight >= scroller.scrollHeight - 2 &&
      loaded < ordered().length && !loading) {
    loading = true;
    setTimeout(() => { loaded = Math.min(ordered().length, loaded + 15); loading = false; mount(); }, 500);
  }
}
function rowHtml(item, position) {
  const status = [item.unread && 'Unread', item.messages > 1 && 'Collapsed',
    item.attachments && 'Has attachments', item.flagged && 'Flagged', item.pinned && 'Pinned'].filter(Boolean);
  const label = [...status, ...(item.draft ? ['[Draft]'] : []), item.who, item.subject, item.shown,
    item.preview + pad, ...(position ? [] : ['No conversations selected'])].join(' ');
  const control = (name, at, action) => '<button title="' + name + '" aria-label="' + name +
    '" style="visibility:hidden;position:absolute;top:2px;width:20px;height:20px;right:' + at +
    'px" onclick="event.stopPropagation();' + (action || '') + '"></button>';
  return '<div role="option" data-convid="' + item.id + '" aria-setsize="' + (position ? 0 : ordered().length) +
    '" aria-selected="' + (item.id === selected) + '" aria-label="' + label + '" style="position:absolute;width:100%;height:100px;overflow:hidden;top:' +
    position * 100 + 'px" onclick="openMessage(\'' + item.id + '\')" onmouseenter="reveal(this)">' +
    (item.pinned ? '' : '<div>' + item.who.split(' ').map(word => word[0]).join('').slice(0, 2) + '</div>') +
    '<div>' + (item.draft ? '<span data-mark hidden>[Draft]</span> ' : '') +
    (item.who ? '<span' + (item.email ? ' title="' + item.email + '"' : '') + '>' + item.who + '</span>' : '') + '</div>' +
    '<div>' + item.subject + '</div>' +
    (item.pinned ? '' : '<div><span title="' + item.stamp + '">' + item.shown + '</span></div><div>' +
      item.preview + pad + '</div>') +
    control(item.unread ? 'Mark as read' : 'Mark as unread', 2, "toggle('" + item.id + "', 'unread')") +
    control(item.pinned ? 'Unpin' : 'Keep this message at the top of your folder', 26, "toggle('" + item.id + "', 'pinned')") +
    (item.messages > 1 ? '<button style="visibility:hidden" aria-label="Expand conversation" aria-expanded="false"></button>' : '') +
    '</div>';
}
// Outlook shows a row's controls a moment after the pointer reaches it.
function reveal(row) {
  setTimeout(() => row.querySelectorAll('button').forEach(button => { button.style.visibility = 'visible'; }), 200);
}
function toggle(id, state) {
  const item = find(id);
  item[state] = !item[state];
  mount();
}
function closeReader() {
  reader.innerHTML = '';
  selected = null;
}
function pane(item, number) {
  const rich = !item.rich ? '' :
    '<div role="presentation" aria-label="To: Dr Recipient; Other, Ms"><span>To:</span>' +
    '<span role="button" aria-label="Dr Recipient">Dr Recipient</span>' +
    '<span role="button" aria-label="Other, Ms">Other, Ms</span></div>' +
    '<div role="presentation" aria-label="Cc: Team List"><span>Cc:</span>' +
    '<span role="button" aria-label="Team List">Team List</span></div>';
  const file = !item.rich && !(item.files || []).includes(number) ? '' :
    '<div role="listbox" aria-label="file attachments"><div role="option" aria-label="notes.pdf Open" ' +
    'oncontextmenu="fileMenu(event, \'' + item.id + '\', ' + number + ')">' +
    '<div title="notes.pdf">notes.pdf</div><div>345 KB</div></div></div>';
  // A picture has a list of its own. Its card shows a thumbnail, and names it in its label alone.
  const picture = !(item.pictures || []).includes(number) ? '' :
    '<div role="listbox" aria-label="image attachments"><div role="option" aria-label="photo (1).png Open 120 KB " ' +
    'oncontextmenu="fileMenu(event, \'' + item.id + '\', ' + number + ', \'photo (1).png\')">' +
    '<div style="width:40px;height:40px"></div></div></div>';
  const links = !item.rich ? '' : ' <a href="https://forms.example.invalid/register">Register here</a>' +
    ' <a href="https://apc01.safelinks.protection.outlook.com/?url=https%3A%2F%2Fwww.example.invalid%2Fa%3Fb%3D1&data=x">' +
    '<img alt="Campus map"></a> <a href="javascript:void(0)">Skip</a>' +
    ' <a href="https://forms.example.invalid/register">Register here</a>';
  // Each message carries a mark of its own in the ids of its parts.
  const mark = 'MSG_' + ('K' + number + item.id).replace(/[^A-Za-z0-9]/g, '');
  const who = number === item.messages ? item.who : 'Earlier sender ' + number;
  return '<div><div aria-label="Email message">' +
    '<span id="' + mark + '_FROM"><span role="button" aria-label="From: ' + who + '">' + who +
    '</span></span> <span id="' + mark + '_DATETIME">' + (item.when || 'Mon 12/7/2026 9:0' + number + ' AM') +
    '</span>' + rich + picture + file + '<div aria-label="Message body">' +
    ((item.empty || []).includes(number) ? '' : 'Body ' + number + ' of ' + item.id + links) + '</div></div></div>';
}
// Move to names a few folders. Any other is found by typing its name, which also
// offers to create a folder of that name, in quotation marks.
function moveMenu() {
  if (!selected) return;
  const here = boxes[current].title.split(' - ')[0];
  filterMenu.innerHTML = '<div role="menu"><input placeholder="Search for a folder"><div></div></div>';
  const [finder, items] = filterMenu.firstElementChild.children;
  const option = (name, action) => {
    const node = document.createElement('div');
    node.setAttribute('role', 'menuitem');
    node.innerText = name;
    node.onclick = action;
    return node;
  };
  const offer = () => {
    const typed = finder.value.trim();
    const names = !typed ? ['Inbox', 'Archive', 'Deleted Items'] :
      Object.values(boxes).filter(box => !box.level).map(box => box.title.split(' - ')[0])
        .filter(name => name.toLowerCase().includes(typed.toLowerCase()));
    items.replaceChildren(...names.filter(name => name !== here).map(name => option(name, () => moveTo(name))),
      ...(typed ? [option('"' + typed + '"', () => createFolder(typed))] : []));
  };
  finder.addEventListener('input', offer);
  offer();
}
function createFolder(name) {
  boxes[name.toLowerCase().replace(' ', '')] = {title: name + ' - 0 items', rows: []};
  showTree();
  moveTo(name);
}
// Outlook names two of the folders in its own words afterwards, and opens the message
// that follows the one that left. The message is marked as read as it leaves, and the
// folder it goes to lists it a moment later.
function moveTo(name) {
  filterMenu.innerHTML = '';
  const at = ordered().findIndex(row => row.id === selected);
  const [item] = source().splice(source().findIndex(row => row.id === selected), 1);
  const key = name.toLowerCase().replace(' ', '');
  item.unread = false;
  setTimeout(() => {
    boxes[key].rows.push(item);
    if (current === key && tab === 'focused') showList();
  }, 1300);
  const notice = document.querySelector('#notice');
  notice.innerText = {Archive: 'Archived', 'Deleted Items': 'Deleted'}[name] || 'Moved to ' + name;
  setTimeout(() => { notice.innerText = ''; }, 1500);
  closeReader();
  const next = ordered()[Math.min(at, ordered().length - 1)];
  setTimeout(() => next ? openMessage(next.id) : showList(), 200);
}
// The menu of a file offers to download it.
function fileMenu(event, id, number, name = 'notes.pdf') {
  event.preventDefault();
  filterMenu.innerHTML = '<div role="menu"><a role="menuitem" download="' + name + '" href="' +
    URL.createObjectURL(new Blob([name + ' of message ' + number + ' of ' + id])) +
    '" onclick="setTimeout(() => { filterMenu.innerHTML = \'\'; }, 0)">Download</a></div>';
}
// A folded message shows a summary line until it is clicked.
function unfold(node, id, number) {
  const item = find(id);
  if (item.jammed && number === 2) return;
  node.setAttribute('aria-expanded', 'true');
  node.onclick = null;
  node.innerHTML = pane(item, number);
}
function openMessage(id) {
  const item = find(id);
  if (item.inert) return;
  if (item.draft) {
    history.replaceState(null, '', '/mail/compose/EDIT-' + id);
    selected = id;
    mount();
    reader.innerHTML = '<div><button>Send</button><div role="textbox" contenteditable="true" ' +
      'aria-label="Message body">Text of ' + id + '</div></div>';
    return;
  }
  if (item.single) {
    history.replaceState(null, '', '/mail/0/' + current + '/id/ITEM-' + id);
    selected = id;
    mount();
    setTimeout(() => {
      reader.innerHTML = '<div id="CONV_' + id + '_SUBJECT">' + item.subject + '</div>' +
        '<div data-app-section="ItemContainer">' +
        pane(item, 1).replace(' aria-label="Email message"', '') + '</div>';
    }, 120);
    return;
  }
  history.replaceState(null, '', '/mail/0/' + current + '/id/' + id);
  // This mailbox marks a message as read when another one is selected.
  if (selected && selected !== id) find(selected).unread = false;
  if (item.atOnce) item.unread = false;
  selected = id;
  mount();
  reader.innerHTML = '<div id="CONV_' + id + '_SUBJECT">' + item.subject + '</div>' +
    '<div data-app-section="ConversationContainer" aria-label="' +
    (item.stated || item.messages + (item.reply ? 1 : 0)) + ' messages"><div></div></div>';
  const items = reader.querySelector('[data-app-section] > div');
  for (let number = 1; number <= item.messages; number++) setTimeout(() => {
    if (!items.isConnected) return;
    // Outlook can show the message of the row alone, until the mailbox is loaded again.
    if (item.stuck && !reloaded && number !== item.messages) return;
    if ((item.folded || []).includes(number)) {
      items.insertAdjacentHTML('beforeend', '<div><div aria-expanded="false" onclick="unfold(this, \'' + id +
        '\', ' + number + ')"><div>Earlier sender ' + number + ' - summary</div></div></div>');
      return;
    }
    items.insertAdjacentHTML('beforeend', '<div><div aria-expanded="true">' + pane(item, number) +
      (item.reply === number ? '<div><div><span>Away Person</span>' +
        '<button aria-label="Delete automatic replies"></button></div>' +
        '<div><span role="button" aria-label="From: Away Person" hidden></span>' +
        '<div aria-label="Message body">I am away until Monday.</div></div></div>' : '') + '</div></div>');
  }, 120 * number);
}
document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  // An open menu takes the key for itself.
  if (filterMenu.innerHTML) return void (filterMenu.innerHTML = '');
  closeReader();
  mount();
});
// Outlook opens a link to a message only when the message is near the top of its folder.
const link = location.pathname.match(/^\/mail\/0\/([a-z]+)\/id\/(.+)$/);
if (link && boxes[link[1]]) current = link[1];
showTree();
showList();
if (link) {
  const id = decodeURIComponent(link[2]);
  if (boxes[link[1]] && ordered().slice(0, 5).some(row => row.id === id)) openMessage(id);
  else history.replaceState(null, '', '/mail/0/');
}
</script>
"""


CALENDAR = """
<button onclick="openEvent(true)">New event</button>
<div role="grid"><button id="event" aria-label="Workshop, Monday at 9 AM"
  onclick="showEvent()">Workshop</button></div>
<div id="pane"></div><div role="status"></div>
<script>
const pane = document.querySelector("#pane");
const status = document.querySelector('[role="status"]');
let title = "Workshop";
function showEvent() {
  pane.innerHTML = '<div role="dialog"><h2></h2><button onclick="openEvent(false)">Edit</button></div>';
  pane.querySelector("h2").textContent = title;
}
function openEvent(fresh) {
  pane.innerHTML = '<div role="dialog">' +
    '<input placeholder="Add a title for the event">' +
    '<input role="combobox" aria-label="Start date" value="12/07/2026">' +
    '<input role="combobox" aria-label="End date" value="12/07/2026">' +
    '<input role="combobox" aria-label="Start time" value="9:00 AM">' +
    '<input role="combobox" aria-label="End time" value="10:00 AM">' +
    '<input role="combobox" aria-label="Start Time Zone" value="Singapore">' +
    '<input role="combobox" aria-label="End Time Zone" value="Singapore">' +
    '<button onclick="saveEvent()">Save</button>' +
    '<button onclick="askDelete()">Delete</button></div>';
  pane.querySelector('input').value = fresh ? '' : title;
}
function saveEvent() {
  title = pane.querySelector('input').value;
  document.querySelector('#event').ariaLabel = title + ', Monday at 9 AM';
  pane.innerHTML = "";
  status.textContent = "Event saved";
}
function askDelete() {
  pane.innerHTML = '<div role="alertdialog"><button onclick="dropEvent()">Delete event</button></div>';
}
function dropEvent() {
  document.querySelector('#event').remove();
  pane.innerHTML = "";
  status.textContent = "Event deleted";
}
document.addEventListener('keydown', event => { if (event.key === 'Escape') pane.innerHTML = ''; });
</script>
"""

PEOPLE = """
<button onclick="edit(false)">New contact</button>
<div role="listbox" aria-label="Your contacts"></div>
<div id="panel"></div><div id="editor"></div><div role="status"></div>
<script>
const contacts = [{first:"Example", last:"Person", email:"example@example.invalid"}];
const list = document.querySelector('[role="listbox"]');
const panel = document.querySelector('#panel');
const editor = document.querySelector('#editor');
const status = document.querySelector('[role="status"]');
let selected = 0;
function draw() {
  list.innerHTML = '';
  contacts.forEach((contact, index) => {
    const row = document.createElement('button');
    row.setAttribute('role', 'option');
    row.textContent = contact.first + ' ' + contact.last;
    row.onclick = () => {
      selected = index;
      row.setAttribute('aria-selected', 'true');
      panel.innerHTML = '<button onclick="edit(true)">Edit contact</button>' +
        '<button onclick="askDelete()">Delete contact</button>';
    };
    list.append(row);
  });
}
function edit(existing) {
  status.textContent = '';
  editor.innerHTML = '<div role="dialog"><input aria-label="First name">' +
    '<input aria-label="Last name"><input aria-label="Email address">' +
    '<button>SAVE_LABEL</button></div>'.replace('SAVE_LABEL', existing ? 'Save' : 'Create');
  const fields = editor.querySelectorAll('input');
  if (existing) {
    const item = contacts[selected];
    [fields[0].value, fields[1].value, fields[2].value] = [item.first, item.last, item.email];
  }
  editor.querySelector('button').onclick = () => {
    const item = {first:fields[0].value, last:fields[1].value, email:fields[2].value};
    if (existing) contacts[selected] = item; else contacts.push(item);
    draw();
    editor.innerHTML = "";
    status.textContent = existing ? "Contact updated" : "Contact created";
  };
}
function askDelete() {
  editor.innerHTML = '<div role="alertdialog"><button onclick="dropContact()">Delete contact</button></div>';
}
function dropContact() {
  contacts.splice(selected, 1);
  editor.innerHTML = panel.innerHTML = "";
  status.textContent = "Contact deleted";
  draw();
}
draw();
</script>
"""

TASKS = """
<h2 class="listTitle">Work</h2>
<nav aria-label="Lists"><button onclick="this.setAttribute('aria-current', 'true')">Work</button></nav>
<input aria-label="Add a task" onkeydown="if (event.key === 'Enter') add(this)">
<div id="items"></div><div id="details"></div><div role="status"></div>
<script>
const items = document.querySelector("#items");
const details = document.querySelector("#details");
const status = document.querySelector('[role="status"]');
let selected;
function add(input) {
  const row = document.createElement("div");
  row.setAttribute("role", "listitem");
  const button = document.createElement("button");
  button.textContent = input.value;
  button.onclick = () => openTask(row);
  const check = document.createElement("input");
  check.type = "checkbox";
  check.setAttribute("aria-label", "Mark as completed");
  row.append(button, check);
  items.append(row);
  input.value = "";
}
function openTask(row) {
  selected = row;
  const button = row.querySelector("button");
  details.innerHTML = '<section role="region"><input aria-label="Task title">' +
    '<button onclick="askDelete()">Delete task</button></section>';
  details.firstElementChild.ariaLabel = "Details for task " + button.textContent;
  const field = details.querySelector('input');
  field.value = button.textContent;
  field.onkeydown = event => {
    if(event.key === "Enter") {
      button.textContent = field.value;
      details.innerHTML = "";
    }
  };
}
function askDelete() {
  details.innerHTML = '<div role="alertdialog"><button onclick="dropTask()">Delete task</button></div>';
}
function dropTask() {
  selected.remove();
  details.innerHTML = "";
  status.textContent = "Task deleted";
}
</script>
"""

TASK_GRID = """
<meta charset="utf-8">
<div role="alertdialog">
  <h2>Welcome to To Do!</h2>
  <p>One place for all your tasks</p>
  <button aria-label="Close" onclick="document.querySelector('nav').removeAttribute('aria-hidden'); this.parentElement.remove();">×</button>
</div>
<nav aria-label="Lists" aria-hidden="true">
  <div role="option" aria-label="Tasks, 0 tasks, Selected" aria-selected="true">Tasks</div>
</nav>
<h2 class="listTitle">Tasks</h2>
<input aria-label="List Tasks" placeholder="Add a task" onkeydown="if(event.key==='Enter') add(this)">
<div id="grid" role="grid"></div>
<div id="panel"></div>
<div role="status"></div>
<script>
const grid = document.querySelector('#grid');
const panel = document.querySelector('#panel');
let task;
let completed = false;
let expanded = false;
function add(input) {
  task = input.value;
  input.value = '';
  draw();
}
function draw() {
  grid.replaceChildren();
  if (!task) return;
  if (completed) {
    const toggle = document.createElement('button');
    toggle.textContent = 'Completed';
    toggle.ariaExpanded = String(expanded);
    toggle.onclick = () => { expanded = !expanded; draw(); };
    grid.append(toggle);
    if (!expanded) return;
  }
  const row = document.createElement('div');
  row.role = 'row';
  const check = document.createElement('span');
  check.role = 'checkbox';
  check.ariaLabel = 'Mark as completed ' + task;
  check.ariaChecked = String(completed);
  check.textContent = 'Status';
  check.onclick = () => { completed = !completed; expanded = false; draw(); };
  const cell = document.createElement('div');
  cell.role = 'gridcell';
  cell.tabIndex = 0;
  cell.textContent = task;
  cell.ariaLabel = 'Title ' + task + '. Use the space or enter key to enter edit mode. To open details press Alt+I. Title';
  cell.onkeydown = event => {
    if (event.altKey && event.key.toLowerCase() === 'i') openDetails();
    else if (event.key === 'Enter' && event.target === cell) {
      const input = document.createElement('input');
      input.value = task;
      input.onkeydown = key => {
        if (key.key === 'Enter') { task = input.value; draw(); }
      };
      cell.replaceChildren(input);
      input.focus();
    }
  };
  row.append(check, cell);
  grid.append(row);
}
function openDetails() {
  panel.innerHTML = '<aside><span></span><button onclick="askDelete()">Delete task</button></aside>';
  panel.querySelector('span').textContent = task;
}
function askDelete() {
  panel.innerHTML = '<div role="dialog" aria-labelledby="prompt" style="width:0;height:0"><div id="prompt"></div>' +
    '<button onclick="removeTask()">Delete task</button></div>';
  panel.querySelector('#prompt').textContent = '“' + task + '” will be permanently deleted.';
}
function removeTask() {
  task = undefined;
  panel.replaceChildren();
  draw();
  document.querySelector('[role=status]').textContent = 'Task deleted';
}
</script>
"""


class DedicatedOutlookTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self, pages):
        if not chromium_installed():
            if os.environ.get("NTU_TEST_REQUIRE_CHROMIUM") == "1":
                self.fail("Chromium is required for Outlook operations")
            self.skipTest("Optional Chromium is unavailable")

        async def respond(route):
            url = urlsplit(route.request.url)
            body = pages.get((url.hostname, url.path))
            if body is None and url.path.startswith("/mail/0/"):
                body = pages.get((url.hostname, "/mail/0/*"))
            if body is not None:
                await route.fulfill(content_type="text/html", body=body)
            else:
                await route.abort()

        application = create_server("personal")
        self.addAsyncCleanup(application.ntu_application.close)
        self.application = application.ntu_application
        owner = self.application.chromium
        context = await owner.run(owner.acquire)

        async def prepare():
            await context.route("**/*", respond)
            page = await context.new_page()
            await page.goto("https://outlook.cloud.microsoft/mail/0/")
            return OutlookBrowser(page)

        try:
            workspace = await owner.run(prepare)
            session = self.application.outlook_session

            @asynccontextmanager
            async def operation():
                # The session lets one operation use the browser at a time.
                async with session._lock:
                    yield workspace

            with (
                patch.object(session, "operation", operation),
                patch.object(
                    OutlookSession,
                    "signed_in",
                    new_callable=PropertyMock,
                    return_value=True,
                ),
            ):
                async with Client(application) as client:
                    yield client
        finally:
            await owner.run(owner.release, context)

    async def invoke(self, client, name, **args):
        result = await client.call_tool("outlook_" + name, args)
        self.assertFalse(result.is_error, result.content)
        return result.structured_content

    async def refused(self, client, name, **args):
        result = await client.call_tool("outlook_" + name, args)
        self.assertTrue(result.is_error, result.structured_content)
        return result.content[0].text

    async def test_rows_report_who_subject_time_and_preview(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            inbox = await self.invoke(client, "list_inbox", limit=5)
            self.assertEqual((inbox["view"], inbox["folder"]), ("focused", "Inbox"))
            self.assertEqual((inbox["filter"], inbox["total_in_view"]), ("all", 32))
            # The dates of the rows are stated in the mailbox's own time zone.
            self.assertEqual(inbox["time_zone"], "Singapore Standard Time")
            self.assertEqual(inbox["inbox_unread_count"], 1)
            pinned, thread, unread = (inbox["messages"][index] for index in (0, 1, 2))
            # A pinned row displays two lines. Its date and preview are in its label.
            self.assertEqual(
                pinned["display_lines"], ["Sender 00", "Subject inbox-0000"]
            )
            self.assertEqual(
                {
                    key: pinned[key]
                    for key in ("sender", "subject", "received", "preview")
                },
                {
                    "sender": "Sender 00",
                    "subject": "Subject inbox-0000",
                    "received": "Fri 12/04",
                    "preview": "Preview of inbox-0000",
                },
            )
            self.assertEqual((pinned["pinned"], pinned["flagged"]), (True, True))
            self.assertEqual(thread["received"], "9/22/2026")
            self.assertTrue(thread["conversation_collapsed"])
            self.assertEqual(
                {
                    key: value
                    for key, value in unread.items()
                    if key != "accessible_label"
                },
                {
                    "message_id": "inbox-0002",
                    "sender": "Sender 02",
                    "sender_email": "s02@example.invalid",
                    "recipients": None,
                    "subject": "Subject inbox-0002",
                    "received": "Mon 12/7/2026 9:42 PM",
                    "received_at": "2026-12-07T21:42",
                    "preview": "Preview of inbox-0002",
                    "unread": True,
                    "draft": False,
                    "pinned": False,
                    "flagged": False,
                    "has_attachments": True,
                    "conversation_collapsed": None,
                    "display_lines": [
                        "S0",
                        "Sender 02",
                        "Subject inbox-0002",
                        "9:42 PM",
                        "Preview of inbox-0002",
                    ],
                },
            )

            sent = await self.invoke(client, "list_messages", folder="sent items")
            self.assertEqual((sent["view"], sent["folder"]), ("folder", "Sent Items"))
            row = sent["messages"][0]
            self.assertEqual(row["recipients"], "Dr Recipient; Ms Other")
            self.assertIsNone(row["sender"])
            self.assertEqual(row["subject"], "Subject sent-0001")

    async def test_pinned_rows_can_be_left_out_or_listed_alone(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            ids = lambda listing: [row["message_id"] for row in listing["messages"]]
            self.assertEqual(
                ids(await self.invoke(client, "list_inbox", limit=3)),
                ["inbox-0000", "inbox-0001", "inbox-0002"],
            )
            # The rows left out do not count towards the limit, which here reaches
            # past the ten rows Outlook loads first.
            recent = await self.invoke(client, "list_inbox", limit=12, pinned="exclude")
            self.assertEqual(ids(recent), [f"inbox-{n:04}" for n in range(2, 14)])
            self.assertFalse(recent["complete"])
            only = await self.invoke(client, "list_inbox", limit=25, pinned="only")
            self.assertEqual(ids(only), ["inbox-0000", "inbox-0001"])
            self.assertTrue(only["complete"])
            everything = await self.invoke(client, "list_inbox", limit=25)
            self.assertEqual(len(everything["messages"]), 25)

    async def test_folders_open_by_name_path_or_counted_label(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            folders = (await self.invoke(client, "list_folders"))["folders"]
            self.assertEqual(
                [
                    (
                        f["path"],
                        f["name"],
                        f["item_count"],
                        f["unread_count"],
                        f["selected"],
                    )
                    for f in folders
                ],
                [
                    ("Inbox", "Inbox", 45, 1, True),
                    ("Sent Items", "Sent Items", 2, 0, False),
                    ("Projects", "Projects", 0, 0, False),
                    ("Deleted Items", "Deleted Items", 3, 1, False),
                    ("Deleted Items/Projects", "Projects", None, None, False),
                    ("Archive", "Archive", 5, 0, False),
                    ("Drafts", "Drafts", 3, None, False),
                    ("Junk Email", "Junk Email", 3, 1, False),
                ],
            )
            for name in ("Archive", "archive", "Archive - 5 items (0 unread)"):
                archive = await self.invoke(client, "list_messages", folder=name)
                self.assertEqual(archive["folder"], "Archive")
                self.assertEqual(
                    [row["message_id"] for row in archive["messages"]],
                    ["archive-0001", "archive-0002"],
                )
                self.assertTrue(archive["complete"])
                await self.invoke(client, "list_inbox", limit=1)

            empty = await self.invoke(client, "list_messages", folder="Projects")
            self.assertEqual((empty["folder"], empty["messages"]), ("Projects", []))
            self.assertTrue(empty["complete"])
            nested = await self.invoke(
                client, "list_messages", folder="Deleted Items/Projects"
            )
            self.assertEqual(nested["messages"][0]["message_id"], "removed-0001")

            message = await self.refused(client, "list_messages", folder="Reports")
            self.assertIn("no folder named Reports", message)
            self.assertIn("Deleted Items/Projects", message)

    async def test_a_folder_shown_in_two_sections_needs_its_path(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): """
                <button>New mail</button>
                <div role="treeitem" aria-level="1">Favorites</div>
                <div role="treeitem" aria-level="2" aria-selected="false" title="Reports - 2 items (0 unread)">Reports</div>
                <div role="treeitem" aria-level="1">Shared mailbox</div>
                <div role="treeitem" aria-level="2" aria-selected="false" title="Reports - 9 items (1 unread)">Reports</div>
            """
        }
        async with self.connect(pages) as client:
            message = await self.refused(client, "list_messages", folder="Reports")
            self.assertIn("Favorites/Reports, Shared mailbox/Reports", message)

    async def test_a_message_is_read_from_whichever_view_is_open(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_messages", folder="Archive")
            listing = await self.invoke(client, "list_inbox", limit=25)
            deep = listing["messages"][20]["message_id"]

            # The inbox is on screen, and a link to an archived message is refused.
            archived = await self.invoke(
                client, "read_message", message_id="archive-0001", message_limit=30
            )
            self.assertEqual(archived["message_count"], 6)
            self.assertEqual(
                [message["body"] for message in archived["messages"]],
                [f"Body {number} of archive-0001" for number in range(1, 7)],
            )

            # Outlook has not loaded this far down the inbox when it reopens it.
            await self.invoke(client, "list_messages", folder="Sent Items")
            found = await self.invoke(client, "read_message", message_id=deep)
            self.assertEqual(found["subject"], "Subject " + deep)

            again = await self.invoke(
                client, "read_message", message_id="archive-0001", message_limit=30
            )
            self.assertEqual(len(again["messages"]), 6)
            update = await self.invoke(client, "mark_as_unread", message_id=deep)
            self.assertEqual(update["outcome"], "unread")

            message = await self.refused(
                client, "read_message", message_id="nowhere-0001"
            )
            self.assertIn("List the folder or repeat the search", message)

    async def test_a_search_result_is_read_after_leaving_the_search(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            results = await self.invoke(
                client, "search_messages", query="isread:yes", limit=25
            )
            target = results["messages"][-1]["message_id"]
            listing = await self.invoke(client, "list_inbox")
            self.assertEqual(listing["messages"][0]["message_id"], "old-inbox-row")
            result = await self.invoke(client, "read_message", message_id=target)
            self.assertEqual(result["messages"][0]["body"], "Body 11")

    async def test_a_conversation_is_read_whole_with_its_automatic_reply(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_inbox", limit=10)
            thread = await self.invoke(client, "read_message", message_id="inbox-0003")
            self.assertEqual(thread["message_count"], 4)
            self.assertEqual(
                [
                    (message["sender"], message["body"], message["automatic_reply"])
                    for message in thread["messages"]
                ],
                [
                    ("Earlier sender 1", "Body 1 of inbox-0003", False),
                    ("Earlier sender 2", "Body 2 of inbox-0003", False),
                    ("Away Person", "I am away until Monday.", True),
                    ("Sender 03", "Body 3 of inbox-0003", False),
                ],
            )
            self.assertEqual(thread["messages"][0]["received"], "Mon 12/7/2026 9:01 AM")
            self.assertIsNone(thread["next_message_offset"])

            # Outlook counts a message that it never displays.
            short = await self.invoke(client, "read_message", message_id="inbox-0004")
            self.assertEqual(short["message_count"], 3)
            self.assertEqual(len(short["messages"]), 2)
            self.assertEqual(short["undisplayed_messages"], 1)
            self.assertEqual(thread["undisplayed_messages"], 0)

    async def test_folded_messages_are_opened_and_missing_ones_are_counted(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            bodies = lambda result: [m["body"] for m in result["messages"]]
            await self.invoke(client, "list_messages", folder="Sent Items")
            # Outlook shows only the newest message of this conversation open.
            folded = await self.invoke(client, "read_message", message_id="sent-0002")
            self.assertEqual(
                bodies(folded), [f"Body {n} of sent-0002" for n in range(1, 5)]
            )
            self.assertEqual(
                (folded["message_count"], folded["undisplayed_messages"]), (4, 0)
            )

            await self.invoke(client, "list_messages", folder="Deleted Items")
            # Outlook shows this one's last message alone until the mailbox is loaded again.
            partial = await self.invoke(
                client, "read_message", message_id="deleted-0002"
            )
            self.assertEqual(
                bodies(partial), [f"Body {n} of deleted-0002" for n in range(1, 4)]
            )
            self.assertEqual(partial["undisplayed_messages"], 0)

            # A message that stays folded is reported and is not passed off as read.
            jammed = await self.invoke(
                client, "read_message", message_id="deleted-0003"
            )
            self.assertEqual(
                bodies(jammed), ["Body 1 of deleted-0003", "Body 3 of deleted-0003"]
            )
            self.assertEqual(
                (jammed["message_count"], jammed["undisplayed_messages"]), (3, 1)
            )

    async def test_a_message_names_its_recipients_files_and_links(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_messages", folder="Archive")
            result = await self.invoke(
                client, "read_message", message_id="archive-0002"
            )
            message = result["messages"][0]
            self.assertEqual(message["to"], ["Dr Recipient", "Other, Ms"])
            self.assertEqual(message["cc"], ["Team List"])
            self.assertEqual(
                (message["received"], message["received_at"]),
                ("Mon 12/7/2026 9:01 AM", "2026-12-07T09:01"),
            )
            self.assertEqual(
                message["attachments"], [{"name": "notes.pdf", "size": "345 KB"}]
            )
            self.assertEqual(result["attachments"], ["notes.pdf"])
            # Outlook's link protection is taken off, a repeated link is listed once,
            # and a link that runs a script is left out.
            self.assertEqual(
                message["links"],
                [
                    {
                        "text": "Register here",
                        "url": "https://forms.example.invalid/register",
                    },
                    {"text": "Campus map", "url": "https://www.example.invalid/a?b=1"},
                ],
            )
            later = await self.invoke(
                client, "read_message", message_id="archive-0002", body_offset=5
            )
            self.assertEqual(later["messages"][0]["links"], [])
            plain = await self.invoke(client, "read_message", message_id="archive-0001")
            self.assertEqual(
                [(m["to"], m["cc"], m["links"]) for m in plain["messages"]],
                [([], [], [])] * 6,
            )

    async def test_a_message_is_read_once_its_header_is_whole(self):
        # On a page that has just loaded, Outlook draws a message's people last.
        late = r"""
<script>
const whole = pane;
window.pane = (item, number) => {
  const holder = document.createElement('div');
  holder.innerHTML = whole(item, number);
  const sender = holder.querySelector('[id$="_FROM"]');
  const { id, innerHTML: card } = sender;
  const lines = [...holder.querySelectorAll('[aria-label^="To: "], [aria-label^="Cc: "]')];
  const names = lines.map(line => line.innerHTML);
  sender.innerHTML = '';
  lines.forEach(line => line.remove());
  const later = (delay, draw) => setTimeout(() => {
    const shown = document.getElementById(id);
    if (shown) draw(shown);
  }, delay);
  later(250, shown => { shown.innerText = sender.innerText; });
  later(500, shown => lines.forEach(line => {
    line.innerHTML = line.getAttribute('aria-label');
    shown.parentElement.append(line);
  }));
  later(750, shown => { shown.innerHTML = card; });
  later(900, () => lines.forEach((line, index) => { line.innerHTML = names[index]; }));
  return holder.innerHTML;
};
</script>"""
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX + late}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_messages", folder="Archive")
            result = await self.invoke(
                client, "read_message", message_id="archive-0002"
            )
            message = result["messages"][0]
            self.assertTrue(message["sender"])
            self.assertEqual(message["to"], ["Dr Recipient", "Other, Ms"])
            self.assertEqual(message["cc"], ["Team List"])

    async def test_a_folder_without_conversations_shows_single_messages(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            junk = await self.invoke(client, "list_messages", folder="Junk Email")
            self.assertEqual(
                [row["message_id"] for row in junk["messages"]],
                ["junk-0001", "junk-0002", "junk-0003"],
            )
            # Outlook puts the message's own id in the address, not the row's.
            first = await self.invoke(client, "read_message", message_id="junk-0001")
            self.assertEqual(
                (first["message_id"], first["message_count"], first["subject"]),
                ("junk-0001", 1, "Subject junk-0001"),
            )
            self.assertEqual(first["undisplayed_messages"], 0)
            (message,) = first["messages"]
            self.assertTrue(message["body"].startswith("Body 1 of junk-0001"))
            self.assertEqual(message["sender"], "Sender 01")
            self.assertEqual(message["to"], ["Dr Recipient", "Other, Ms"])
            self.assertEqual(message["received_at"], "2026-12-07T09:01")
            self.assertEqual(
                [file["name"] for file in message["attachments"]], ["notes.pdf"]
            )
            second = await self.invoke(client, "read_message", message_id="junk-0002")
            self.assertEqual(
                [m["body"] for m in second["messages"]], ["Body 1 of junk-0002"]
            )
            again = await self.invoke(client, "read_message", message_id="junk-0001")
            self.assertEqual(again["messages"], first["messages"])
            # The same row is found from another view, and acted on.
            await self.invoke(client, "list_inbox", limit=1)
            after = await self.invoke(client, "read_message", message_id="junk-0002")
            self.assertEqual(after["messages"], second["messages"])
            marked = await self.invoke(client, "mark_as_unread", message_id="junk-0002")
            self.assertEqual(marked["outcome"], "unread")

    async def test_a_draft_is_named_as_one_and_left_as_it_was(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            for _ in range(2):
                # The mark is drawn after the row. The rows read the same either way.
                drafts = await self.invoke(client, "list_messages", folder="Drafts")
                self.assertEqual(
                    [
                        (
                            row["message_id"],
                            row["draft"],
                            row["recipients"],
                            row["subject"],
                        )
                        for row in drafts["messages"]
                    ],
                    [
                        ("draft-0001", True, "Dr Recipient", "Subject draft-0001"),
                        ("draft-0002", True, None, "(No subject)"),
                        ("draft-0003", True, "Ms Other", "Subject draft-0003"),
                    ],
                )
                self.assertEqual(
                    {row["received_at"] for row in drafts["messages"]},
                    {"2026-12-07T21:42"},
                )
                await asyncio.sleep(0.5)
            inbox = await self.invoke(client, "list_inbox", limit=3)
            self.assertEqual({row["draft"] for row in inbox["messages"]}, {False})

            for message_id in ("draft-0001", "draft-0002"):
                message = await self.refused(
                    client, "read_message", message_id=message_id
                )
                self.assertIn("is a draft", message)
                # The editor Outlook opened is closed again, with nothing typed or sent.
                workspace = await self.invoke(client, "workspace")
                self.assertNotIn(
                    "Send", [control["name"] for control in workspace["controls"]]
                )
            # Outlook does not open again a draft whose row it already has chosen.
            await self.invoke(client, "list_messages", folder="Drafts")
            self.assertIn(
                "is a draft",
                await self.refused(client, "read_message", message_id="draft-0003"),
            )

    async def test_a_message_without_text_has_an_empty_body_and_a_settled_date(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_messages", folder="Deleted Items")
            read = await self.invoke(client, "read_message", message_id="deleted-0004")
            self.assertEqual(
                [(m["body"], m["body_length"]) for m in read["messages"]],
                [("Body 1 of deleted-0004", 22), ("", 0)],
            )
            self.assertEqual(read["undisplayed_messages"], 0)
            # 12 March and 3 December 2026 are both Thursdays. The list's own dates
            # show that this mailbox writes the month first.
            self.assertEqual(
                [(m["received"], m["received_at"]) for m in read["messages"]],
                [("Thu 3/12/2026 5:30 PM", "2026-03-12T17:30")] * 2,
            )

    async def test_a_file_is_downloaded_from_the_message_that_carries_it(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            with (
                TemporaryDirectory() as local,
                patch.dict(self.application._settings, {"NTU_DOWNLOAD_DIR": local}),
            ):

                def file(message_id, name, **chosen):
                    return {
                        "message_id": message_id,
                        "attachment_name": "notes.pdf",
                        "destination": str(Path(local) / name),
                        **chosen,
                    }

                await self.invoke(client, "list_messages", folder="Deleted Items")
                # The first and third messages carry a file of the same name, and
                # Outlook shows the first one folded.
                message = await self.refused(
                    client, "download_attachment", **file("deleted-0005", "any.pdf")
                )
                self.assertIn("messages 0, 2", message)
                self.assertIn("message_offset", message)
                for offset in (2, 0):
                    saved = await self.invoke(
                        client,
                        "download_attachment",
                        **file("deleted-0005", f"{offset}.pdf", message_offset=offset),
                    )
                    self.assertEqual(
                        Path(saved["file_saved"]).read_text(),
                        f"notes.pdf of message {offset + 1} of deleted-0005",
                    )
                beyond = await self.refused(
                    client,
                    "download_attachment",
                    **file("deleted-0005", "none.pdf", message_offset=3),
                )
                self.assertIn("shows 3 messages", beyond)

                # Each message of the conversation has a mark of its own, which is
                # the same whenever the conversation is read and chooses the message.
                read = await self.invoke(
                    client, "read_message", message_id="deleted-0005"
                )
                marks = [message["item_id"] for message in read["messages"]]
                self.assertEqual(
                    marks, ["K1deleted0005", "K2deleted0005", "K3deleted0005"]
                )
                self.assertEqual(read["time_zone"], "Singapore Standard Time")
                newest = await self.invoke(
                    client,
                    "read_message",
                    message_id="deleted-0005",
                    message_offset=2,
                )
                self.assertEqual(
                    [message["item_id"] for message in newest["messages"]], marks[2:]
                )
                saved = await self.invoke(
                    client,
                    "download_attachment",
                    **file("deleted-0005", "marked.pdf", item_id=marks[2]),
                )
                self.assertEqual(
                    Path(saved["file_saved"]).read_text(),
                    "notes.pdf of message 3 of deleted-0005",
                )
                unknown = await self.refused(
                    client,
                    "download_attachment",
                    **file("deleted-0005", "none.pdf", item_id="K9deleted0005"),
                )
                self.assertIn("no message with that item_id", unknown)
                both = await self.refused(
                    client,
                    "download_attachment",
                    **file(
                        "deleted-0005", "none.pdf", item_id=marks[0], message_offset=0
                    ),
                )
                self.assertIn("not both", both)

                # A picture is listed apart from the files, and its card shows a
                # thumbnail where a file's card shows its name.
                read = await self.invoke(
                    client, "read_message", message_id="deleted-0001"
                )
                self.assertEqual(
                    read["messages"][0]["attachments"],
                    [
                        {"name": "photo (1).png", "size": "120 KB"},
                        {"name": "notes.pdf", "size": "345 KB"},
                    ],
                )
                self.assertEqual(read["attachments"], ["photo (1).png", "notes.pdf"])
                saved = await self.invoke(
                    client,
                    "download_attachment",
                    message_id="deleted-0001",
                    attachment_name="photo (1).png",
                    destination=str(Path(local) / "photo.png"),
                )
                self.assertEqual(
                    Path(saved["file_saved"]).read_text(),
                    "photo (1).png of message 1 of deleted-0001",
                )

                # A message shown on its own, which Outlook marks as read when opened.
                await self.invoke(client, "list_messages", folder="Junk Email")
                saved = await self.invoke(
                    client, "download_attachment", **file("junk-0003", "junk.pdf")
                )
                self.assertEqual(
                    Path(saved["file_saved"]).read_text(),
                    "notes.pdf of message 1 of junk-0003",
                )
                junk = await self.invoke(client, "list_messages", folder="Junk Email")
                self.assertEqual(
                    [row["unread"] for row in junk["messages"]], [False, False, True]
                )
                self.assertEqual(
                    sorted(os.listdir(local)),
                    ["0.pdf", "2.pdf", "junk.pdf", "marked.pdf", "photo.png"],
                )

    async def test_a_move_is_confirmed_repeatable_and_leaves_the_next_message_unread(
        self,
    ):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:

            async def other():
                listing = await self.invoke(client, "list_inbox", view="other")
                return [
                    (row["message_id"], row["unread"]) for row in listing["messages"]
                ]

            self.assertEqual(
                await other(),
                [("other-0001", True), ("other-0002", False), ("other-0003", True)],
            )
            # Outlook says "Archived", and opens the unread message that follows.
            moved = await self.invoke(
                client, "archive_message", message_id="other-0002"
            )
            self.assertEqual((moved["outcome"], moved["folder"]), ("moved", "Archive"))
            self.assertIs(moved["unread"], False)
            self.assertEqual(
                await other(), [("other-0001", True), ("other-0003", True)]
            )
            # A second call finds the message where it went and has nothing to do.
            again = await self.invoke(
                client, "archive_message", message_id="other-0002"
            )
            self.assertEqual((again["outcome"], again["unread"]), ("moved", False))
            read = await self.invoke(client, "read_message", message_id="other-0002")
            self.assertEqual(read["messages"][0]["body"], "Body 1 of other-0002")
            archive = await self.invoke(client, "list_messages", folder="Archive")
            self.assertEqual(
                [row["message_id"] for row in archive["messages"]],
                ["archive-0001", "archive-0002", "other-0002"],
            )

            # The message that follows this one is marked as read as soon as it opens.
            deleted = await self.invoke(
                client, "delete_message", message_id="other-0003"
            )
            self.assertEqual(
                (deleted["outcome"], deleted["folder"]), ("moved", "Deleted Items")
            )
            self.assertEqual(await other(), [("other-0001", True)])
            back = await self.invoke(
                client, "move_message", message_id="other-0003", folder="Inbox"
            )
            self.assertEqual(back["outcome"], "moved")
            inbox = await self.invoke(client, "list_inbox", limit=25, filter="unread")
            self.assertIn(
                "other-0003", [row["message_id"] for row in inbox["messages"]]
            )

            # Outlook offers to create a folder of a name it does not know. The
            # offer is not taken, and the menu is closed.
            message = await self.refused(
                client, "move_message", message_id="other-0003", folder="Reports"
            )
            self.assertIn("Reports option in Move to", message)
            workspace = await self.invoke(client, "workspace")
            self.assertNotIn(
                "Archive",
                [c["name"] for c in workspace["controls"] if c["role"] == "menuitem"],
            )
            folders = await self.invoke(client, "list_folders")
            self.assertNotIn("Reports", [row["name"] for row in folders["folders"]])

    async def test_an_unread_message_stays_unread_when_it_is_moved_or_the_work_fails(
        self,
    ):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:

            async def unread(folder=None):
                listing = (
                    await self.invoke(client, "list_messages", folder=folder)
                    if folder
                    else await self.invoke(client, "list_inbox", view="other")
                )
                return [
                    row["message_id"] for row in listing["messages"] if row["unread"]
                ]

            # This mailbox marks other-0001 as read as soon as it is opened.
            self.assertEqual(await unread(), ["other-0001", "other-0003"])
            opened = []

            async def unreadable(page, message_id, **reading):
                await open_conversation(page, message_id)
                opened.append(await row_state(page, message_id))
                raise OutlookError("Outlook did not show the messages.")

            with patch.object(outlook_client, "conversation", unreadable):
                message = await self.refused(
                    client, "read_message", message_id="other-0001"
                )
            self.assertIn("did not show the messages", message)
            self.assertEqual([state["unread"] for state in opened], [False])
            self.assertEqual(await unread(), ["other-0001", "other-0003"])

            # A reply opens the message before it finds that it cannot be written.
            message = await self.refused(
                client, "reply_message", message_id="other-0001", body="Thank you."
            )
            self.assertIn("Reply control", message)
            self.assertEqual(await unread(), ["other-0001", "other-0003"])

            message = await self.refused(
                client, "move_message", message_id="other-0001", folder="Reports"
            )
            self.assertIn("Reports option in Move to", message)
            self.assertEqual(await unread(), ["other-0001", "other-0003"])

            # Outlook marks the message as read as it leaves, and lists it in the
            # other folder a moment later. It is unread there.
            moved = await self.invoke(
                client, "archive_message", message_id="other-0001"
            )
            self.assertEqual((moved["outcome"], moved["unread"]), ("moved", True))
            self.assertEqual(await unread("Archive"), ["other-0001"])
            self.assertEqual(await unread(), ["other-0003"])

            # Move to names Archive and Deleted Items. Another folder is found by
            # typing its name, beside an offer to create one.
            moved = await self.invoke(
                client, "move_message", message_id="other-0001", folder="junk email"
            )
            self.assertEqual((moved["outcome"], moved["unread"]), ("moved", True))
            self.assertEqual(await unread("Junk Email"), ["junk-0003", "other-0001"])
            self.assertEqual(await unread("Archive"), [])
            folders = await self.invoke(client, "list_folders")
            self.assertEqual(
                [row["name"] for row in folders["folders"]].count("Junk Email"), 1
            )

            # The Inbox lists it again in one of its tabs.
            moved = await self.invoke(
                client, "move_message", message_id="other-0001", folder="Inbox"
            )
            self.assertEqual((moved["outcome"], moved["unread"]), ("moved", True))
            inbox = await self.invoke(client, "list_inbox", limit=25, filter="unread")
            self.assertEqual(
                [row["message_id"] for row in inbox["messages"]],
                ["inbox-0002", "other-0001"],
            )

    async def test_several_conversations_are_read_in_one_call(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_inbox", limit=10)
            await self.invoke(client, "list_messages", folder="Drafts")
            batch = await self.invoke(
                client,
                "read_messages",
                message_ids=["inbox-0002", "draft-0001", "missing-0001", "inbox-0005"],
                body_limit=500,
            )
            results = batch["results"]
            self.assertEqual(
                [result["message_id"] for result in results],
                ["inbox-0002", "draft-0001", "missing-0001", "inbox-0005"],
            )
            # One that cannot be read says why, and the others are read all the same.
            self.assertEqual(
                [result["conversation"] is None for result in results],
                [False, True, True, False],
            )
            self.assertIn("draft", results[1]["error"])
            self.assertIn("could not find that message", results[2]["error"])
            self.assertEqual(
                [
                    result["conversation"]["messages"][0]["body"]
                    for result in (results[0], results[3])
                ],
                ["Body 1 of inbox-0002", "Body 1 of inbox-0005"],
            )
            self.assertEqual(
                [result["error"] for result in (results[0], results[3])], [None, None]
            )
            self.assertTrue(results[0]["conversation"]["unread"])
            inbox = await self.invoke(client, "list_inbox", limit=10)
            self.assertEqual(
                [row["message_id"] for row in inbox["messages"] if row["unread"]],
                ["inbox-0002"],
            )

            message = await self.refused(
                client,
                "read_messages",
                message_ids=[f"inbox-{n:04}" for n in range(11)],
            )
            self.assertIn("message_ids", message)
            message = await self.refused(client, "read_messages", message_ids=[])
            self.assertIn("message_ids", message)

    async def test_reading_leaves_an_unread_message_unread(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:

            async def unread(view="focused"):
                listing = await self.invoke(client, "list_inbox", limit=10, view=view)
                return [
                    row["message_id"] for row in listing["messages"] if row["unread"]
                ]

            self.assertEqual(await unread(), ["inbox-0002"])
            first = await self.invoke(client, "read_message", message_id="inbox-0002")
            self.assertEqual(first["messages"][0]["body"], "Body 1 of inbox-0002")
            self.assertTrue(first["unread"])
            # This mailbox marks a message as read when another one is selected.
            other = await self.invoke(client, "read_message", message_id="inbox-0005")
            self.assertFalse(other["unread"])
            self.assertEqual(await unread(), ["inbox-0002"])

            marked = await self.invoke(
                client, "read_message", message_id="inbox-0002", mark_read=True
            )
            self.assertFalse(marked["unread"])
            self.assertEqual(await unread(), [])

            # A mailbox that marks a message as read as soon as it is opened.
            self.assertEqual(await unread("other"), ["other-0001", "other-0003"])
            at_once = await self.invoke(client, "read_message", message_id="other-0001")
            self.assertTrue(at_once["unread"])
            self.assertEqual(await unread("other"), ["other-0001", "other-0003"])

    async def test_a_listing_continues_from_its_cursor(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            expected = [f"inbox-{n:04}" for n in range(32)]
            ids = lambda listing: [row["message_id"] for row in listing["messages"]]
            first = await self.invoke(client, "list_inbox", limit=12)
            self.assertEqual(ids(first), expected[:12])
            self.assertEqual((first["complete"], first["total_in_view"]), (False, 32))

            # The list is still on screen, and the reading goes on from where it stopped.
            second = await self.invoke(
                client, "list_inbox", limit=12, cursor=first["next_cursor"]
            )
            self.assertEqual(ids(second), expected[12:24])
            self.assertEqual((second["complete"], second["total_in_view"]), (False, 32))

            # Another folder was opened in between, so the row is found again from the top.
            await self.invoke(client, "list_messages", folder="Archive")
            last = await self.invoke(
                client, "list_inbox", limit=12, cursor=second["next_cursor"]
            )
            self.assertEqual(ids(last), expected[24:])
            self.assertEqual((last["complete"], last["total_in_view"]), (True, 32))
            self.assertIsNone(last["next_cursor"])

            # A cursor works with the option that leaves the pinned rows out.
            recent = await self.invoke(client, "list_inbox", limit=20, pinned="exclude")
            rest = await self.invoke(
                client,
                "list_inbox",
                limit=20,
                pinned="exclude",
                cursor=recent["next_cursor"],
            )
            self.assertEqual(ids(recent) + ids(rest), expected[2:])
            self.assertTrue(rest["complete"])

            sent = await self.invoke(
                client, "list_messages", folder="Sent Items", limit=1
            )
            self.assertEqual((ids(sent), sent["complete"]), (["sent-0001"], False))
            more = await self.invoke(
                client,
                "list_messages",
                folder="Sent Items",
                limit=5,
                cursor=sent["next_cursor"],
            )
            self.assertEqual((ids(more), more["complete"]), (["sent-0002"], True))

            # The cursor of one list names a row that another list does not hold.
            message = await self.refused(
                client, "list_messages", folder="Archive", cursor=first["next_cursor"]
            )
            self.assertIn("List again without a cursor", message)
            message = await self.refused(client, "list_inbox", cursor="page-2")
            self.assertIn("not a cursor from an Outlook listing", message)

    async def test_filters_and_tabs_choose_the_rows(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:

            async def rows(tool="list_inbox", **options):
                listing = await self.invoke(client, tool, limit=25, **options)
                return (
                    [row["message_id"] for row in listing["messages"]],
                    listing["view"],
                    listing["filter"],
                    listing["complete"],
                )

            self.assertEqual(
                await rows(filter="unread"), (["inbox-0002"], "focused", "unread", True)
            )
            # Outlook's filter button turns a filter off before it offers another.
            self.assertEqual(
                await rows(filter="flagged"),
                (["inbox-0000"], "focused", "flagged", True),
            )
            self.assertEqual(
                await rows(filter="has_files"),
                (["inbox-0002"], "focused", "has_files", True),
            )
            everything, view, shown, _ = await rows()
            self.assertEqual((len(everything), view, shown), (25, "focused", "all"))

            self.assertEqual(
                await rows(view="other"),
                (["other-0001", "other-0002", "other-0003"], "other", "all", True),
            )
            self.assertEqual(
                await rows(view="other", filter="unread"),
                (["other-0001", "other-0003"], "other", "unread", True),
            )
            # A filter that matches nothing leaves no list on screen.
            self.assertEqual(
                await rows(view="other", filter="flagged"),
                ([], "other", "flagged", True),
            )
            self.assertEqual(len((await rows(view="other"))[0]), 3)
            self.assertEqual(
                await rows(view="other", filter="flagged"),
                ([], "other", "flagged", True),
            )
            self.assertEqual((await rows())[1:3], ("focused", "all"))

            self.assertEqual(
                await rows("list_messages", folder="Archive", filter="unread"),
                ([], "folder", "unread", True),
            )
            self.assertEqual(
                await rows("list_messages", folder="Archive"),
                (["archive-0001", "archive-0002"], "folder", "all", True),
            )
            # A message found through a filtered tab is read from that tab.
            await rows(view="other", filter="unread")
            await self.invoke(client, "list_messages", folder="Archive")
            found = await self.invoke(
                client, "read_message", message_id="other-0003", mark_read=True
            )
            self.assertEqual(found["subject"], "Subject other-0003")
            # Now read, it no longer matches the filter that listed it.
            await self.invoke(client, "list_messages", folder="Archive")
            again = await self.invoke(client, "read_message", message_id="other-0003")
            self.assertEqual(
                (again["subject"], again["unread"]), ("Subject other-0003", False)
            )

            message = await self.refused(client, "list_inbox", filter="to_me")
            self.assertIn("did not offer the To me filter", message)

    async def test_a_mailbox_without_tabs_has_no_other_view(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            listing = await self.invoke(client, "list_inbox")
            self.assertEqual(listing["view"], "inbox")
            message = await self.refused(client, "list_inbox", view="other")
            self.assertIn("does not split its Inbox", message)

    async def test_search_covers_every_folder_or_the_one_named(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            ids = lambda listing: [row["message_id"] for row in listing["messages"]]
            # Outlook was set to search another folder, as it is after one was open.
            everywhere = await self.invoke(
                client, "search_messages", query="isread:yes", limit=5
            )
            self.assertEqual(ids(everywhere), [f"result-{n}" for n in range(5)])
            self.assertEqual(
                (everywhere["view"], everywhere["folder"]), ("search", None)
            )
            # Outlook counts only the results it has loaded so far.
            self.assertEqual(
                (everywhere["complete"], everywhere["total_in_view"]), (False, None)
            )
            rest = await self.invoke(
                client,
                "search_messages",
                query="isread:yes",
                limit=25,
                cursor=everywhere["next_cursor"],
            )
            self.assertEqual(ids(rest), [f"result-{n}" for n in range(5, 12)])
            self.assertTrue(rest["complete"])

            inbox = await self.invoke(
                client, "search_messages", query="isread:yes", folder="Inbox", limit=25
            )
            self.assertEqual(ids(inbox), ["result-0", "result-1", "result-2"])
            self.assertEqual((inbox["folder"], inbox["complete"]), ("Inbox", True))

            # When the folder holds no match, Outlook lists what the other folders
            # hold. None of that is in the folder that was asked for.
            none = await self.invoke(
                client, "search_messages", query="elsewhere", folder="Inbox", limit=25
            )
            self.assertEqual(
                (none["messages"], none["folder"], none["complete"]),
                ([], "Inbox", True),
            )
            self.assertEqual((none["total_in_view"], none["next_cursor"]), (0, None))
            anywhere = await self.invoke(
                client, "search_messages", query="elsewhere", limit=25
            )
            self.assertEqual(len(ids(anywhere)), 12)

    async def test_a_search_is_not_left_in_the_folder_that_was_open(self):
        ids = lambda listing: [row["message_id"] for row in listing["messages"]]
        everything = [f"result-{n}" for n in range(12)]
        # The list of a folder takes the focus back from the first click on the
        # search box, so Outlook does not show where it searches until the box is
        # clicked again.
        archive = SEARCH.replace(
            'aria-label="Inbox folder, 17 unread messages" aria-selected="true">Inbox<',
            'aria-label="Archive folder" aria-selected="true">Archive<',
        )
        self.assertNotEqual(archive, SEARCH)
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): archive.replace(
                "let shy = 0;", "let shy = 1;"
            )
        }
        async with self.connect(pages) as client:
            found = await self.invoke(
                client, "search_messages", query="isread:yes", limit=25
            )
            self.assertEqual((ids(found), found["folder"]), (everything, None))

        # An Inbox that has not been searched shows no choice before the results,
        # which then say that every folder was searched.
        unasked = SEARCH.replace("let shy = 0;", "let shy = 99;").replace(
            ">Archive</button>", ">All folders</button>"
        )
        self.assertEqual(unasked.count("All folders</button>"), 1)
        pages = {("outlook.cloud.microsoft", "/mail/0/"): unasked}
        async with self.connect(pages) as client:
            found = await self.invoke(
                client, "search_messages", query="isread:yes", limit=25
            )
            self.assertEqual((ids(found), found["folder"]), (everything, None))

        # Outlook searched the open folder all the same. The results say so, and
        # the search is made again.
        once = SEARCH.replace("let firstSubmit = true;", "let firstSubmit = false;")
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): once.replace(
                "let stubborn = 0;", "let stubborn = 1;"
            )
        }
        async with self.connect(pages) as client:
            found = await self.invoke(
                client, "search_messages", query="budget", limit=25
            )
            self.assertEqual(ids(found), everything)

        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): once.replace(
                "let stubborn = 0;", "let stubborn = 9;"
            )
        }
        async with self.connect(pages) as client:
            message = await self.refused(
                client, "search_messages", query="budget", limit=25
            )
            self.assertIn("did not search every folder", message)

    async def test_calls_made_together_take_turns_and_keep_their_own_results(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            await self.invoke(client, "list_messages", folder="Archive")
            archive, other, thread, sent, inbox, reply = await asyncio.gather(
                self.invoke(client, "list_messages", folder="Archive"),
                self.invoke(client, "list_inbox", view="other"),
                self.invoke(client, "read_message", message_id="archive-0001"),
                self.invoke(client, "list_messages", folder="Sent Items"),
                self.invoke(client, "list_inbox", limit=3, filter="unread"),
                self.invoke(client, "read_message", message_id="inbox-0003"),
            )
            ids = lambda listing: [row["message_id"] for row in listing["messages"]]
            self.assertEqual(
                (archive["folder"], ids(archive)),
                ("Archive", ["archive-0001", "archive-0002"]),
            )
            self.assertEqual(
                (other["view"], ids(other)),
                ("other", ["other-0001", "other-0002", "other-0003"]),
            )
            self.assertEqual(
                (thread["message_id"], thread["subject"], len(thread["messages"])),
                ("archive-0001", "Subject archive-0001", 6),
            )
            self.assertEqual(
                (sent["folder"], ids(sent)), ("Sent Items", ["sent-0001", "sent-0002"])
            )
            self.assertEqual((inbox["filter"], ids(inbox)), ("unread", ["inbox-0002"]))
            self.assertEqual(
                (reply["message_id"], reply["subject"], len(reply["messages"])),
                ("inbox-0003", "Subject inbox-0003", 4),
            )

    async def test_pin_and_unpin_use_the_row_without_opening_it(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/*"): MAILBOX}
        async with self.connect(pages) as client:
            pinned = lambda: self.invoke(client, "list_inbox", limit=25, pinned="only")
            listing = await self.invoke(client, "list_inbox", limit=25)
            unread, deep = "inbox-0002", listing["messages"][18]["message_id"]
            await self.invoke(client, "list_messages", folder="Archive")
            for target in (unread, deep, deep):
                update = await self.invoke(client, "pin_message", message_id=target)
                self.assertEqual(
                    update,
                    {
                        "message_id": target,
                        "outcome": "pinned",
                        "folder": None,
                        "unread": None,
                    },
                )
            rows = (await pinned())["messages"]
            self.assertEqual(
                [row["message_id"] for row in rows],
                ["inbox-0000", "inbox-0001", unread, deep],
            )
            # Pinning used the row's own control, so the message was not opened.
            self.assertTrue(rows[2]["unread"])

            for target in (deep, unread, unread):
                update = await self.invoke(client, "unpin_message", message_id=target)
                self.assertEqual(update["outcome"], "unpinned")
            self.assertEqual(
                [row["message_id"] for row in (await pinned())["messages"]],
                ["inbox-0000", "inbox-0001"],
            )
            message = await self.refused(
                client, "pin_message", message_id="nowhere-0001"
            )
            self.assertIn("List the folder or repeat the search", message)

    async def test_search_reads_fresh_virtualized_rows_and_handles_no_matches(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            result = await self.invoke(
                client, "search_messages", query="isread:no", limit=25
            )
            self.assertEqual(result["view"], "search")
            self.assertTrue(result["complete"])
            self.assertIsNone(result["total_in_view"])
            self.assertEqual(result["inbox_unread_count"], 17)
            self.assertEqual(
                [row["message_id"] for row in result["messages"]],
                [f"result-{index}" for index in range(12)],
            )
            self.assertTrue(result["messages"][0]["conversation_collapsed"])

            limited = await self.invoke(
                client, "search_messages", query="isread:no", limit=5
            )
            self.assertEqual(len(limited["messages"]), 5)
            self.assertFalse(limited["complete"])

            empty = await self.invoke(
                client, "search_messages", query="isread:no folder:inbox", limit=25
            )
            self.assertEqual(empty["view"], "search")
            self.assertEqual(empty["messages"], [])
            self.assertEqual(empty["total_in_view"], 0)
            self.assertTrue(empty["complete"])

    async def test_marks_virtualized_search_row_and_handles_missing_proof(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            results = await self.invoke(
                client, "search_messages", query="isread:no", limit=25
            )
            target = results["messages"][-1]["message_id"]
            for operation, state in (
                ("mark_as_read", "read"),
                ("mark_as_read", "read"),
                ("mark_as_unread", "unread"),
            ):
                update = await self.invoke(client, operation, message_id=target)
                self.assertEqual(update["outcome"], state)

            hidden_target = results["messages"][-2]["message_id"]
            update = await self.invoke(client, "mark_as_read", message_id=hidden_target)
            self.assertEqual(update["outcome"], "unconfirmed")
            results = await self.invoke(
                client, "search_messages", query="result", limit=25
            )
            changed = next(
                row for row in results["messages"] if row["message_id"] == hidden_target
            )
            self.assertIs(changed["unread"], False)

    async def test_reads_virtualized_search_rows_without_reloading(self):
        pages = {("outlook.cloud.microsoft", "/mail/0/"): SEARCH}
        async with self.connect(pages) as client:
            results = await self.invoke(
                client, "search_messages", query="isread:yes", limit=25
            )
            first, last = results["messages"][0], results["messages"][-1]
            for row, body in ((first, "Body 0"), (last, "Body 11"), (last, "Body 11")):
                result = await self.invoke(
                    client, "read_message", message_id=row["message_id"]
                )
                self.assertEqual(result["messages"][0]["body"], body)

    async def test_empty_personal_contacts_reads_the_outlook_empty_state(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/people/"): """
                <button>New contact</button>
                <h1>Your contacts</h1>
                <h2>You haven't added any contacts yet</h2>
            """,
        }
        async with self.connect(pages) as client:
            result = await self.invoke(client, "list_contacts")
            self.assertEqual(result["contacts"], [])

    async def test_inbox_switch_waits_for_the_new_folder_rows(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): """
                <button>New mail</button>
                <div role="treeitem" aria-selected="true">Sent Items</div>
                <div role="treeitem" aria-selected="false" onclick="openInbox(this)">Inbox</div>
                <div role="listbox" aria-label="Message list">
                    <div role="option" data-convid="sent-mail">Sent mail</div>
                </div>
                <script>
                history.replaceState(null, "", "/mail/0/sentitems/");
                function openInbox(folder) {
                    folder.previousElementSibling.ariaSelected = "false";
                    folder.ariaSelected = "true";
                    history.replaceState(null, "", "/mail/0/");
                    setTimeout(() => {
                        document.querySelector('[role=listbox]').innerHTML =
                            '<div role="option" data-convid="inbox-mail">Inbox mail</div>';
                    }, 60);
                }
                </script>
            """,
        }
        async with self.connect(pages) as client:
            result = await self.invoke(client, "list_inbox")
            self.assertEqual(
                [row["message_id"] for row in result["messages"]], ["inbox-mail"]
            )

    async def test_settings_opens_directly_from_tasks(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/tasks/"): TASKS,
            (
                "outlook.cloud.microsoft",
                "/mail/0/options/mail/layout",
            ): "<h1>Settings</h1>",
        }
        async with self.connect(pages) as client:
            await self.invoke(client, "workspace", area="tasks")
            result = await self.invoke(client, "workspace", area="settings")
            self.assertEqual(result["area"], "settings")

    async def test_task_lists_are_read_after_to_do_has_synced(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/tasks/"): """
                <meta charset="utf-8">
                <nav aria-label="Lists">
                    <div role="option" aria-label="My Day, 0 tasks, Selected" aria-selected="true">My Day</div>
                    <div role="option" aria-label="Study, 0 tasks" aria-selected="false" onclick="openStudy(this)">Study</div>
                </nav>
                <h2 class="listTitle">My Day</h2>
                <div role="grid"></div>
                <script>
                const app = location.search === "?app";
                if (!app) document.body.textContent = "Get to know Microsoft To Do";
                else setTimeout(() => {
                    document.querySelectorAll("[role=option]")[1].ariaLabel = "Study, 1 task";
                }, 250);
                function openStudy(list) {
                    list.previousElementSibling.ariaSelected = "false";
                    list.ariaSelected = "true";
                    list.ariaLabel = "Study, 1 task, Selected";
                    document.querySelector("h2").textContent = "Study";
                    setTimeout(() => {
                        document.querySelector("[role=grid]").innerHTML =
                            '<div role="row"><div role="gridcell" aria-label="Title Read notes">Read notes</div></div>';
                    }, 250);
                }
                </script>
            """,
        }
        with patch.object(outlook_workspace, "_SETTLED_SECONDS", 0.5):
            async with self.connect(pages) as client:
                lists = await self.invoke(client, "list_tasks")
                self.assertIn(
                    "Study, 1 task", [control["name"] for control in lists["controls"]]
                )
                study = await self.invoke(client, "list_tasks", list_name="Study")
                self.assertIn("Read notes", study["text"])

    async def test_the_people_area_is_read_after_it_has_loaded(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/people/"): """
                <button>Settings</button><p>Loading people</p>
                <script>
                setTimeout(() => {
                    document.querySelector("p").outerHTML =
                        "<button>New contact</button><h1>Your contacts</h1>";
                }, 250);
                </script>
            """,
        }
        async with self.connect(pages) as client:
            result = await self.invoke(client, "workspace", area="people")
            self.assertIn("Your contacts", result["text"])
            self.assertNotIn("Loading", result["text"])

    async def test_to_do_requires_the_signed_in_task_controls(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            (
                "outlook.office.com",
                "/tasks/",
            ): "<h2>Microsoft To Do</h2><button>Get started</button>",
        }
        async with self.connect(pages) as client:
            with patch.object(
                outlook_workspace, "wait_visible", AsyncMock(return_value=False)
            ):
                self.assertIn(
                    "signed-in task list", await self.refused(client, "list_tasks")
                )
                self.assertIn(
                    "signed-in task list",
                    await self.refused(client, "workspace", area="tasks"),
                )

    async def test_to_do_grid_mutations_and_title_specific_delete_confirmation(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/tasks/"): TASK_GRID,
        }
        async with self.connect(pages) as client:
            listed = await self.invoke(client, "list_tasks", list_name="Tasks")
            self.assertEqual(listed["area"], "tasks")
            for operation, arguments, outcome in (
                ("create_task", {"title": "Check notes"}, "created"),
                (
                    "rename_task",
                    {"title": "Check notes", "new_title": "Read notes"},
                    "updated",
                ),
                (
                    "set_task_completion",
                    {"title": "Read notes", "completed": True},
                    "completed",
                ),
                (
                    "set_task_completion",
                    {"title": "Read notes", "completed": False},
                    "reopened",
                ),
                ("delete_task", {"title": "Read notes"}, "deleted"),
            ):
                with self.subTest(operation=operation, outcome=outcome):
                    result = await self.invoke(
                        client, operation, list_name="Tasks", **arguments
                    )
                    self.assertEqual(result["outcome"], outcome)
            listed = await self.invoke(client, "list_tasks", list_name="Tasks")
            self.assertNotIn("Read notes", listed["text"])

    async def test_full_body_continuation_and_collapsed_conversation(self):
        body = "Long email content. " * 1900 + "This is the exact end of the email."
        fixture = f"""
        <div aria-label="Email message">
            <span role="button" aria-label="From: Example Sender"></span>
            <iframe title="Message body" srcdoc="{escape("<p>" + body + "</p>", quote=True)}"></iframe>
        </div>
        <div aria-label="Email message">
            <span role="button" aria-label="From: Example Sender"></span>
            <button aria-expanded="false" onclick="this.nextElementSibling.hidden = false; this.ariaExpanded = 'true'">
                Expand message
            </button>
            <div aria-label="Message body" hidden>Full second email body.</div>
        </div>
        """
        message_id = "fixture1234"
        empty_inbox = """<button>New mail</button>
            <div role="treeitem" aria-selected="true" title="Inbox - 0 items">Inbox</div>
            <span>Nothing in folder</span>"""
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): empty_inbox,
            ("outlook.cloud.microsoft", f"/mail/0/inbox/id/{message_id}"): fixture,
        }
        async with self.connect(pages) as client:
            first = await self.invoke(
                client, "read_message", message_id=message_id, message_limit=1
            )
            self.assertEqual(first["next_message_offset"], 1)
            message = first["messages"][0]
            self.assertEqual(message["body_length"], len(body))
            remainder = await self.invoke(
                client,
                "read_message",
                message_id=message_id,
                message_limit=1,
                body_offset=message["next_body_offset"],
            )
            self.assertEqual(message["body"] + remainder["messages"][0]["body"], body)
            self.assertIsNone(remainder["messages"][0]["next_body_offset"])
            second = await self.invoke(
                client, "read_message", message_id=message_id, message_offset=1
            )
            self.assertEqual(second["messages"][0]["body"], "Full second email body.")

    async def test_an_event_that_cannot_be_read_does_not_block_the_next_call(self):
        # The first time the editor opens, one of its fields is missing.
        broken = CALENDAR.replace(
            "pane.querySelector('input').value = fresh ? '' : title;",
            "pane.querySelector('input').value = title;"
            "if (!window.opened) pane.querySelector('[aria-label=\"End date\"]').remove();"
            "window.opened = true;",
        )
        self.assertNotEqual(broken, CALENDAR)
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/calendar/"): broken,
        }
        target = {"label": "Workshop, Monday at 9 AM", "title": "Workshop"}
        async with self.connect(pages) as client:
            await self.refused(client, "read_calendar_event", target=target)
            current = await self.invoke(client, "read_calendar_event", target=target)
        self.assertEqual(current["event"]["title"], "Workshop")

    async def test_calendar_contacts_and_tasks_use_verified_visible_targets(self):
        pages = {
            ("outlook.cloud.microsoft", "/mail/0/"): "<button>New mail</button>",
            ("outlook.office.com", "/calendar/"): CALENDAR,
            ("outlook.office.com", "/people/"): PEOPLE,
            ("outlook.office.com", "/tasks/"): TASKS,
        }
        async with self.connect(pages) as client:
            event = {
                "title": "New workshop",
                "start": "2026-12-07T09:15",
                "end": "2026-12-07T10:15",
            }
            created = await self.invoke(client, "create_calendar_event", event=event)
            self.assertEqual(created["outcome"], "created")
            target = {"label": "Workshop, Monday at 9 AM", "title": "Workshop"}
            current = await self.invoke(client, "read_calendar_event", target=target)
            self.assertEqual(current["event"]["title"], "Workshop")
            wrong = await client.call_tool(
                "outlook_update_calendar_event",
                {
                    "target": {**target, "title": "Another event"},
                    "event": event,
                },
            )
            self.assertTrue(wrong.is_error)
            await self.invoke(client, "calendar_view")
            updated = await self.invoke(
                client, "update_calendar_event", target=target, event=event
            )
            self.assertEqual(updated["outcome"], "updated")
            deleted = await self.invoke(
                client,
                "delete_calendar_event",
                target={
                    "label": "New workshop, Monday at 9 AM",
                    "title": "New workshop",
                },
            )
            self.assertEqual(deleted["outcome"], "deleted")

            self.assertEqual(
                (await self.invoke(client, "list_contacts"))["contacts"],
                ["Example Person"],
            )
            contact = {
                "first_name": "New",
                "last_name": "Contact",
                "email": "new@example.invalid",
            }
            self.assertEqual(
                (await self.invoke(client, "create_contact", contact=contact))[
                    "outcome"
                ],
                "created",
            )
            updated = await self.invoke(
                client,
                "update_contact",
                target="New Contact",
                contact={"first_name": "Updated"},
            )
            self.assertEqual(updated["name"], "Updated Contact")
            self.assertEqual(updated["outcome"], "updated")
            self.assertEqual(
                (await self.invoke(client, "delete_contact", target="Updated Contact"))[
                    "outcome"
                ],
                "deleted",
            )
            self.assertEqual(
                (await self.invoke(client, "list_contacts"))["contacts"],
                ["Example Person"],
            )

            args = {"title": "Read notes", "list_name": "Work"}
            self.assertEqual(
                (await self.invoke(client, "create_task", **args))["outcome"], "created"
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "set_task_completion", **args, completed=True
                    )
                )["outcome"],
                "completed",
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "set_task_completion", **args, completed=False
                    )
                )["outcome"],
                "reopened",
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "rename_task", **args, new_title="Review notes"
                    )
                )["outcome"],
                "updated",
            )
            view = await self.invoke(client, "workspace", controls_limit=1)
            self.assertEqual(view["next_controls_offset"], 1)
            self.assertNotEqual(
                view["controls"],
                (
                    await self.invoke(
                        client, "workspace", controls_offset=1, controls_limit=1
                    )
                )["controls"],
            )
            self.assertEqual(
                (
                    await self.invoke(
                        client, "delete_task", title="Review notes", list_name="Work"
                    )
                )["outcome"],
                "deleted",
            )
