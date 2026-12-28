# frozen_string_literal: true

require "cgi"

# 在 jekyll-seo-tag 渲染前补齐文章级元数据。
# 不在仓库中重复维护摘要和 CDN 地址，也不读取、缩放或压缩图片。
module DestinyLBSeoMetadata
  DESCRIPTION_LENGTH = 160

  module_function

  def apply(document)
    site = document.site
    document.data["description"] ||= description_for(document, site)
    document.data["author"] ||= site.config["author"] || site.config.dig("social", "name")
    return if document.data["image"]

    image = document.content.match(/!\[[^\]]*\]\(([^)\s]+)/)
    return unless image && document.data["img_path"] && site.config["img_cdn"]

    document.data["image"] = cdn_image_url(
      site.config["img_cdn"],
      document.data["img_path"],
      image[1]
    )
  end

  def description_for(document, site)
    text = document.content.dup
    text.gsub!(/```.*?```/m, " ")
    text.gsub!(/!\[[^\]]*\]\([^)]+\)(\{:[^}]+\})?/, " ")
    text.gsub!(/<[^>]+>/, " ")
    text.gsub!(/\[([^\]]+)\]\([^)]+\)/, "\\1")
    text.gsub!(/\{:[^}]+\}/, " ")
    text.gsub!(/[*_`~]/, "")
    text = CGI.unescapeHTML(text).gsub(/\s+/, " ").strip
    text = site.config["description"].to_s if text.empty?
    return text if text.length <= DESCRIPTION_LENGTH

    "#{text[0, DESCRIPTION_LENGTH].rstrip}…"
  end

  def cdn_image_url(cdn_root, image_directory, filename)
    return filename if filename.match?(%r{\Ahttps?://}i)

    root = cdn_root.to_s.sub(%r{/+\z}, "")
    path = [image_directory, filename].join("/")
    encoded_path = path.split("/").reject(&:empty?).map do |segment|
      CGI.escape(CGI.unescape(segment)).gsub("+", "%20")
    end.join("/")
    "#{root}/#{encoded_path}"
  end
end

Jekyll::Hooks.register :documents, :pre_render do |document, _payload|
  next unless document.collection.label == "posts"

  DestinyLBSeoMetadata.apply(document)
end
