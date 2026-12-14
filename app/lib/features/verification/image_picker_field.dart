import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../../core/config.dart';

class PickedImage {
  PickedImage(this.bytes, this.name);

  final Uint8List bytes;
  final String name;

  MultipartFile toMultipart() => MultipartFile.fromBytes(bytes, filename: name);
}

/// Camera / gallery picker with preview and a client-side 5 MB check (FR-VER-04).
/// Uses bytes (not dart:io File) so it works on every platform.
class ImagePickerField extends StatefulWidget {
  const ImagePickerField({super.key, required this.label, required this.onChanged, this.required = true,
      this.errorText, this.hint});

  final String label;
  final String? hint;
  final bool required;
  final String? errorText;
  final ValueChanged<PickedImage?> onChanged;

  @override
  State<ImagePickerField> createState() => _ImagePickerFieldState();
}

class _ImagePickerFieldState extends State<ImagePickerField> {
  final _picker = ImagePicker();
  PickedImage? _image;
  String? _localError;

  Future<void> _pick(ImageSource source) async {
    try {
      final file = await _picker.pickImage(source: source, maxWidth: 2000, maxHeight: 2000, imageQuality: 85);
      if (file == null) return;
      final bytes = await file.readAsBytes();
      if (bytes.length > AppConfig.maxImageBytes) {
        setState(() => _localError = 'This photo is larger than 5 MB. Please take it again.');
        return;
      }
      final name = file.name.isEmpty ? 'document.jpg' : file.name;
      setState(() {
        _image = PickedImage(bytes, name);
        _localError = null;
      });
      widget.onChanged(_image);
    } catch (_) {
      setState(() => _localError = 'Could not open the camera or gallery. Check app permissions.');
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final error = _localError ?? widget.errorText;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('${widget.label}${widget.required ? '' : ' (optional)'}', style: Theme.of(context).textTheme.titleSmall),
      if (widget.hint != null) Text(widget.hint!, style: Theme.of(context).textTheme.bodySmall),
      const SizedBox(height: 8),
      Container(
        height: 160,
        width: double.infinity,
        decoration: BoxDecoration(
          border: Border.all(color: error != null ? scheme.error : scheme.outline),
          borderRadius: BorderRadius.circular(8),
        ),
        clipBehavior: Clip.antiAlias,
        child: _image == null
            ? Center(child: Icon(Icons.add_a_photo_outlined, size: 40, color: scheme.outline))
            : Image.memory(_image!.bytes, fit: BoxFit.cover),
      ),
      const SizedBox(height: 8),
      Row(children: [
        Expanded(
          child: OutlinedButton.icon(
            style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
            onPressed: () => _pick(ImageSource.camera),
            icon: const Icon(Icons.photo_camera),
            label: const Text('Camera'),
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: OutlinedButton.icon(
            style: OutlinedButton.styleFrom(minimumSize: const Size(0, 48)),
            onPressed: () => _pick(ImageSource.gallery),
            icon: const Icon(Icons.photo_library),
            label: const Text('Gallery'),
          ),
        ),
        if (_image != null && !widget.required) ...[
          const SizedBox(width: 8),
          IconButton(
            tooltip: 'Remove',
            onPressed: () {
              setState(() => _image = null);
              widget.onChanged(null);
            },
            icon: const Icon(Icons.close),
          ),
        ],
      ]),
      if (error != null) Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Text(error, style: TextStyle(color: scheme.error, fontSize: 12)),
      ),
    ]);
  }
}
