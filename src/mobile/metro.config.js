const path = require('node:path');
const { getDefaultConfig } = require('expo/metro-config');

const config = getDefaultConfig(__dirname);
// src/feedback.ts imports the web client's feedback.js from the main app.
config.watchFolders = [path.resolve(__dirname, '../../app/static')];

module.exports = config;
