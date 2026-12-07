import 'package:flutter/material.dart';
import 'core/router/app_router.dart';
import 'core/theme/app_theme.dart';

class FreshTrackApp extends StatelessWidget {
  const FreshTrackApp({super.key});
  @override
  Widget build(BuildContext context) => MaterialApp.router(
    title: 'FreshTrack',
    debugShowCheckedModeBanner: false,
    theme: AppTheme.light,
    routerConfig: appRouter,
  );
}
